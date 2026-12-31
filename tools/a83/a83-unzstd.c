// Stream one exact-size frame to an existing target. The signed installer
// supplies ext4 free ranges in 4 KiB blocks, inclusive start, exclusive end.
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <zstd.h>

#define BLOCK 4096
#define MAX_RANGES 256
static unsigned char input[256 * 1024], output[1024 * 1024];
static const unsigned char zeros[sizeof(output)];
static struct range { uint64_t start, end; } holes[MAX_RANGES];
static size_t count, current;
static uint64_t written;

static int number(const char **p, uint64_t *value) {
    if (**p < '0' || **p > '9') return -1;
    char *end;
    errno = 0;
    *value = strtoull(*p, &end, 10);
    *p = end;
    return errno ? -1 : 0;
}

static int parse(const char *size, const char *map, uint64_t *limit) {
    if (number(&size, limit) || *size || !*limit || *limit > INT64_MAX ||
        *limit % BLOCK) return -1;
    if (!strcmp(map, "-")) return 0;
    uint64_t prev = 0;
    for (;;) {
        uint64_t start, end;
        if (count == MAX_RANGES || number(&map, &start) || *map++ != '-' ||
            number(&map, &end) || !start || start < prev || end <= start ||
            end > *limit / BLOCK) return -1;
        holes[count++] = (struct range){start * BLOCK, end * BLOCK};
        prev = end;
        if (!*map) return 0;
        if (*map++ != ',') return -1;
    }
}

static int emit(int fd, uint64_t pos, size_t len) {
    const unsigned char *p = output;
    while (len) {
        while (current < count && pos >= holes[current].end) current++;
        size_t n = len;
        int skip = 0;
        if (current < count) {
            struct range h = holes[current];
            skip = pos >= h.start;
            uint64_t room = (skip ? h.end : h.start) - pos;
            if (room < n) n = room;
        }
        // Even in free space, preserve any nonzero bytes in the input.
        if (!skip || memcmp(p, zeros, n)) {
            ssize_t rc = pwrite(fd, p, n, pos);
            if (rc < 0 && errno == EINTR) continue;
            if (rc <= 0) return -1;
            n = rc;
            written += n;
        }
        pos += n;
        p += n;
        len -= n;
    }
    return 0;
}

static int decode(int fd, uint64_t limit, ZSTD_DStream *stream) {
    uint64_t pos = 0;
    ZSTD_inBuffer in = {input, 0, 0};
    ZSTD_outBuffer out = {output, sizeof(output), 0};
    for (;;) {
        if (in.pos == in.size) {
            in.size = fread(input, 1, sizeof(input), stdin);
            in.pos = 0;
        }
        size_t before = out.pos;
        size_t ret = ZSTD_decompressStream(stream, &out, &in);
        if (ZSTD_isError(ret) || out.pos > limit - pos) return 1;
        if (ret && !in.size && out.pos == before) return 1;
        // Input refills can split a 4 KiB page. Batch across them to avoid
        // read-modify-write on the recovery kernel's block device cache.
        if (!ret || out.pos == out.size) {
            if (emit(fd, pos, out.pos)) { perror("pwrite"); return 1; }
            pos += out.pos;
            out.pos = 0;
        }
        if (!ret) break;
    }
    return pos != limit || in.pos != in.size || getchar() != EOF || ferror(stdin);
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--version")) return puts(ZSTD_versionString()) < 0;
    uint64_t limit, capacity;
    if (argc != 4 || parse(argv[1], argv[2], &limit)) return 2;
    if (!strcmp(argv[3], "--check")) return 0;
    struct timespec start, end;
    clock_gettime(CLOCK_MONOTONIC, &start);
    int fd = open(argv[3], O_WRONLY | O_EXCL | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) { perror("open target"); return 1; }
    struct stat st;
    if (fstat(fd, &st)) return 1;
    if (S_ISBLK(st.st_mode)) {
        if (ioctl(fd, BLKGETSIZE64, &capacity)) return 1;
    } else if (S_ISREG(st.st_mode)) {
        capacity = st.st_size; // host regression using pre-sized files
    } else return 1;
    if (capacity != limit) return 1;
    ZSTD_DStream *stream = ZSTD_createDStream();
    if (!stream || ZSTD_isError(ZSTD_initDStream(stream))) return 1;
    int failed = decode(fd, limit, stream);
    ZSTD_freeDStream(stream);
    if (fsync(fd)) { perror("fsync"); failed = 1; }
    if (close(fd)) { perror("close"); failed = 1; }
    if (failed) return 1;
    clock_gettime(CLOCK_MONOTONIC, &end);
    fprintf(stderr, "A83 %s written=%" PRIu64 " skipped=%" PRIu64 " elapsed=%.3fs\n",
            argv[3], written, limit - written,
            (double)(end.tv_sec - start.tv_sec) + (end.tv_nsec - start.tv_nsec) / 1e9);
    return 0;
}
