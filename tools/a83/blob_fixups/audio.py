"""Recreate the former Volla audio staging directory from original ELF and XML."""
from pathlib import Path
import subprocess


def stage(base, entries, target, patchelf):
    files = {Path(path): Path(key.split('/', 1)[1]) for key, (path, _) in entries.items()
             if key.startswith('volla12-audio/')}
    private = {p.name: rel.name for p, rel in files.items()
               if p.name.endswith('.so') and p.name != rel.name}
    private["libladder.so"] = "liba83_audio12_ladder.so"  # restored to public name after staging
    for raw, rel in files.items():
        p, out = base / raw, target / rel
        name = out.name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(p.read_bytes())
        if rel.as_posix() == 'etc/audio_effects.xml':
            effects = p.read_text()
            effects = effects.replace('9f35ed76-0b66-4330-8f79-e39ca266dc7c', 'bb392ec0-8d4d-11e0-a896-0002a5d5c51b')
            effects = effects.replace('300abe9f-dfc5-4340-9c4b-79ef1be4e651', 'c06c8400-8e06-11e0-9cb6-0002a5d5c51b')
            effects = effects.replace('3387eb70-9896-4338-90f5-b2de883864c9', 'aa8130e0-66fc-11e0-bad0-0002a5d5c51b')
            out.write_text(effects.replace('path="libaudiopreprocessing.so"', 'path="liba83_audio12_preprocessing.so"'))
        if rel.parts[0] == 'etc':
            continue
        opts = []
        if p.name in private:
            opts += ['--set-soname', name]
        for need in subprocess.check_output([patchelf, '--print-needed', p], text=True).splitlines():
            if need in private:
                opts += ['--replace-needed', need, private[need]]
        if opts:
            subprocess.run([patchelf, *opts, out], check=True)

        replacements = {
            b'libaudio_param_parser-vnd.so\0': b'liba83io_param_parser-vnd.so\0',
            b'libaudiocustparam_vendor.so\0': b'liba83iocustparam_vendor.so\0',
        }
        if p.name == 'libaudio_param_parser-vnd.so':
            replacements.update({
                b'/vendor/etc/audio_param/\0': b'/vendor/etc/audio_v12xx/\0',
                b'/data/vendor/audiohal/audio_param/\0': b'/data/vendor/audiohal/audio_v12xx/\0',
            })
        data = out.read_bytes()
        for old, new in replacements.items():
            assert len(old) == len(new)
            data = data.replace(old, new)
        out.write_bytes(data)



def apply(filename, data, origin, relative):
    if origin == "volla12-audio" and relative == "lib/hw/audio.primary.mt6763.so":
        # Use the identical public ladder library without growing the ELF.
        private = b"\0liba83_audio12_ladder.so\0"
        if data.count(private) != 1:
            raise ValueError(f"unexpected audio dependency in {relative}")
        public = b"\0libladder.so\0"
        filename.write_bytes(data.replace(private, public.ljust(len(private), b"\0")))

    if origin == "volla12-platform" and relative == "etc/aurisys_config.xml":
        # The Volla speech enhancer requires PCM_8_24_BIT for recording.
        filename.write_bytes(data.replace(b"/vendor/etc/audio_param", b"/vendor/etc/audio_v12xx"))
    if origin == "volla12-platform" and filename.name in {
        "lib_speech_enh.so", "libaudiocompensationfilterc.so",
        "libaudiocompensationfilter_vendor.so",
    }:
        # Both dlopen names and DT_NEEDED must resolve to the same parser
        # and customer library as the primary HAL. The names have equal length.
        for old, new in ((b"libaudio_param_parser-vnd.so\0", b"liba83io_param_parser-vnd.so\0"),
                         (b"libaudiocustparam_vendor.so\0", b"liba83iocustparam_vendor.so\0")):
            data = data.replace(old, new)
        filename.write_bytes(data)
