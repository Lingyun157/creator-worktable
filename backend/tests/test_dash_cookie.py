"""回归测试：cookie 归一化 + DASH 选流 + 降级链边界（不依赖网络 / 真实 ffmpeg）。

注意：这里刻意**不**替换 `BilibiliApiClient` 整体，只替换它的 `_get_json`，
以便真实走一遍 `playurl()` 的方法签名——历史上正是因为测试用了一个「什么都接受」
的假 client，才漏掉 `playurl(..., fourk=1)` 参数不存在、DASH 通道必然 TypeError、
从而永久降级到 720P30 的问题。
"""
import pathlib

import app.services.parsers.bilibili_api as ba
from app.services.parsers.cookie_utils import normalize_cookie_to_dict

# ---------------- cookie 归一化 ----------------
HEADER = "SESSDATA=abc; bili_jct=def"
NETSCAPE = (
    "# Netscape HTTP Cookie File\n"
    ".bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\tabc\n"
    ".bilibili.com\tTRUE\t/\tFALSE\t0\tbili_jct\tdef\n"
)
JSON = '[{"name":"SESSDATA","value":"abc"},{"name":"bili_jct","value":"def"}]'

EXPECT = "SESSDATA=abc; bili_jct=def"

assert ba.normalize_cookie_to_header(HEADER) == EXPECT, "header"
assert ba.normalize_cookie_to_header(NETSCAPE) == EXPECT, "netscape"
assert ba.normalize_cookie_to_header(JSON) == EXPECT, "json"
assert ba.normalize_cookie_to_header(None) is None
assert normalize_cookie_to_dict(NETSCAPE) == {"SESSDATA": "abc", "bili_jct": "def"}

# 脏输入：整段被引号包住（JSON.stringify(document.cookie)）、只多一个前导引号、
# JSON 对象、带 Cookie: 前缀——这些曾导致第一个字段名变成 `"SESSDATA`，B站判定未登录。
DIRTY = [
    ('"SESSDATA=abc; bili_jct=def"', "整段成对引号"),
    ('"SESSDATA=abc; bili_jct=def', "单个前导引号（线上真实故障形态）"),
    ('{"SESSDATA": "abc", "bili_jct": "def"}', "JSON 对象"),
    ("Cookie: SESSDATA=abc; bili_jct=def", "Cookie: 前缀"),
    ("  SESSDATA=abc；bili_jct=def  ", "中文分号 + 前后空白"),
    ('{"SESSDATA":"abc","bili_jct":"def"}\n', "JSON 对象 + 换行"),
]
for raw, label in DIRTY:
    got = ba.normalize_cookie_to_header(raw)
    assert got == EXPECT, f"{label} 归一化错误：{got!r}"
print("[OK] cookie 归一化：Header / Netscape / JSON 数组 / JSON 对象 / 引号与前缀脏输入均正确")

# ---------------- DASH 选流（只 mock _get_json，走真实 playurl 签名） ----------------
DASH = {
    "video": [
        {"id": 80, "baseUrl": "v80", "frame_rate": "30.000", "bandwidth": 3_000_000, "width": 1920, "height": 1080},
        {"id": 116, "baseUrl": "v116", "frame_rate": "60.000", "bandwidth": 6_000_000, "width": 1920, "height": 1080},
        {"id": 64, "baseUrl": "v64", "frame_rate": "30.000", "bandwidth": 2_000_000, "width": 1280, "height": 720},
        {"id": 120, "baseUrl": "v120", "frame_rate": "60.000", "bandwidth": 20_000_000, "width": 3840, "height": 2160},
    ],
    "audio": [
        {"id": 30280, "baseUrl": "a192", "bandwidth": 192_000},
        {"id": 30250, "baseUrl": "a64", "bandwidth": 64_000},
    ],
}

captured: list[dict] = []


def fake_get_json(self, url, params):
    captured.append(dict(params))
    if params.get("fnval") == 16:
        return {"dash": DASH}
    return {"durl": [{"url": "v-progressive", "size": 1}], "quality": 64, "accept_quality": [64]}


ba.BilibiliApiClient._get_json = fake_get_json

# 原画质（大会员权限 qn=127）→ 平台最高：4K
v, a, qn, fps, w, h = ba.resolve_dash(bvid="BVx", cid=1, quality=ba.QualityCode.ORIGINAL)
assert v == "v120" and qn == 120 and (w, h) == (3840, 2160), (v, qn, w, h)
assert a == "a192", "应选最高码率音频轨"
print(f"[OK] DASH 选流：原画质 → 4K (id={qn}, {w}x{h}, {fps}fps)")

# 1080P 档位 → 1080P60（高度封顶 1080，不会被 4K 越档，也不会因 id=116>80 被判无权限）
v, a, qn, fps, w, h = ba.resolve_dash(bvid="BVx", cid=1, quality=ba.QualityCode.Q1080P)
assert v == "v116" and qn == 116 and fps == 60.0, (v, qn, fps)
print(f"[OK] DASH 选流：1080P 档位 → 1080P60 (id={qn}, {fps}fps)")

# 720P 档位 → 只能 720P30
v, a, qn, fps, w, h = ba.resolve_dash(bvid="BVx", cid=1, quality=ba.QualityCode.Q720P)
assert v == "v64" and qn == 64 and fps == 30.0, (v, qn, fps)
print(f"[OK] DASH 选流：720P 档位 → 720P30 (id={qn}, {fps}fps)")

# 请求参数必须是 DASH（fnval=16）且带 fourk=1，否则拿不到 60fps / 4K 轨
assert captured and all(p["fnval"] == 16 for p in captured), captured
assert all(p.get("fourk") == 1 for p in captured), captured
print("[OK] playurl 请求参数：fnval=16 + fourk=1（真实方法签名可接受）")

# ---------------- 无 ffmpeg 时明确报错（交由 jobs 降级） ----------------
import types

orig_config = ba.config
ba.config = types.SimpleNamespace(resolve_ffmpeg=lambda: None)
try:
    ba.download_dash(bvid="BVx", cid=1, target=pathlib.Path("/tmp/x.mp4"), quality=ba.QualityCode.ORIGINAL)
    print("[FAIL] 无 ffmpeg 时未抛错")
except ba.BilibiliApiError as e:
    assert "ffmpeg" in str(e)
    print("[OK] download_dash 无 ffmpeg → 抛明确异常（交由 jobs 降级 yt-dlp）")
finally:
    ba.config = orig_config

print("\nALL VERIFY PASSED")
