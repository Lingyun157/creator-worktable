"""临时验证：cookie 归一化 + DASH 选流逻辑（不依赖网络 / 真实 ffmpeg）。"""
import sys
import types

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

assert ba.normalize_cookie_to_header(HEADER) == "SESSDATA=abc; bili_jct=def", "header"
assert ba.normalize_cookie_to_header(NETSCAPE) == "SESSDATA=abc; bili_jct=def", "netscape"
assert ba.normalize_cookie_to_header(JSON) == "SESSDATA=abc; bili_jct=def", "json"
assert ba.normalize_cookie_to_header(None) is None
assert normalize_cookie_to_dict(NETSCAPE) == {"SESSDATA": "abc", "bili_jct": "def"}
print("[OK] cookie 归一化：Header / Netscape / JSON 三种格式均正确")

# ---------------- DASH 选流（mock playurl） ----------------
DASH = {
    "video": [
        {"id": 80, "baseUrl": "v80", "frame_rate": "30.000", "bandwidth": 3_000_000, "width": 1920, "height": 1080},
        {"id": 116, "baseUrl": "v116", "frame_rate": "60.000", "bandwidth": 6_000_000, "width": 1920, "height": 1080},
        {"id": 64, "baseUrl": "v64", "frame_rate": "30.000", "bandwidth": 2_000_000, "width": 1280, "height": 720},
    ],
    "audio": [{"id": 30280, "baseUrl": "a", "bandwidth": 192_000}],
}

class FakeClient:
    def __init__(self, *a, **k):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *e):
        return False
    def playurl(self, *, bvid, cid, qn, fnval, fourk):
        assert fnval == 16, "resolve_dash 必须走 fnval=16"
        return {"dash": DASH}

ba.BilibiliApiClient = FakeClient

# 原画质(大会员权限 qn=127) → 应选 1080P60
v, a, qn, fps, w, h = ba.resolve_dash(bvid="BVx", cid=1, quality=ba.QualityCode.ORIGINAL)
assert v == "v116" and fps == 60.0 and qn == 116, (v, fps, qn)
print(f"[OK] DASH 选流：大会员原画质 → 1080P60 (id={qn}, {fps}fps)")

# 720P 权限(qn=64) → 只能选 720P30
v, a, qn, fps, w, h = ba.resolve_dash(bvid="BVx", cid=1, quality=ba.QualityCode.Q720P)
assert v == "v64" and fps == 30.0 and qn == 64, (v, fps, qn)
print(f"[OK] DASH 选流：720P 权限 → 720P30 (id={qn}, {fps}fps)")

# ---------------- download_dash 无 ffmpeg 时明确报错（降级链上游） ----------------
import types as _types
_orig_config = ba.config
ba.config = _types.SimpleNamespace(resolve_ffmpeg=lambda: None)
try:
    ba.download_dash(bvid="BVx", cid=1, target=__import__("pathlib").Path("/tmp/x.mp4"),
                     quality=ba.QualityCode.ORIGINAL)
    print("[FAIL] 无 ffmpeg 时未抛错")
except ba.BilibiliApiError as e:
    assert "ffmpeg" in str(e)
    print("[OK] download_dash 无 ffmpeg → 抛明确异常（交由 jobs 降级 yt-dlp）")
finally:
    ba.config = _orig_config

print("\nALL VERIFY PASSED")
