// SPDX-License-Identifier: Apache-2.0
#pragma once

namespace a83 {
// A.40 init, project 17101 only. The software project is NOT the LK ID.
struct Variant {
    int operator_id;
    int profile;
    int software_project;
    const char* hw;
    const char* device;
    const char* model;
};

constexpr Variant variants[] = {
    { 8,  1, 17101, "BD011", "A83js",   "OPPO A83js"},
    { 9,  2, 17102, "BD012", "A83jst",  "OPPO A83jst"},
    {13,  3, 17103, "BD011", "A83j",    "OPPO A83j"},
    {14,  4, 17105, "BD012", "A83jt",   "OPPO A83jt"},
    {16,  5, 17310, "BD057", "CPH1729", "CPH1729"},
    {11,  6, 17307, "BD053", "CPH1729", "CPH1729"},
    {10,  7, 17309, "BD055", "CPH1729", "CPH1729"},
    {35,  8, 17111, "BD011", "A83",     "OPPO A83"},
    {36,  9, 17113, "BD012", "A83t",    "OPPO A83t"},
    {38, 10, 17181, "BD011", "PAEM00",  "OPPO PAEM00"},
    {39, 11, 17182, "BD012", "PAET00",  "OPPO PAET00"},
    {41, 12, 17391, "BD057", "CPH1827", "CPH1827"},
    {42, 13, 17393, "BD053", "CPH1827", "CPH1827"},
    {43, 14, 17395, "BD053", "CPH1807", "CPH1807"},
    {44, 15, 17397, "BD053", "CPH1805", "CPH1805"},
};

constexpr const Variant* lookup(int project, int operator_id) {
    if (project != 17101) return nullptr;
    for (const auto& v : variants)
        if (v.operator_id == operator_id) return &v;
    return nullptr;
}
}  // namespace a83
