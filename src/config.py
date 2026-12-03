"""Central config for the clip machine. All platform numbers come from the
2026-08 research pass; sources logged in the project consult."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FFMPEG = "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"
FFPROBE = "/opt/homebrew/opt/ffmpeg-full/bin/ffprobe"
MODELS_DIR = ROOT / "models"
WORK_DIR = ROOT / "work"
CLIPS_DIR = ROOT / "clips"
MUSIC_DIR = ROOT / "music"

# Output frame
OUT_W, OUT_H = 1080, 1920

# Cross-platform text safe rectangle (union of TikTok/Reels/Shorts UI zones):
# keep every caption pixel inside this box.
SAFE_X0, SAFE_X1 = 90, 990          # 900px wide centered
SAFE_Y0, SAFE_Y1 = 260, 1660        # 1400px tall centered
CAPTION_Y_TOP = 1200                # caption block lives at Y 1200-1550
CAPTION_Y_BOTTOM = 1550
HOOK_Y = 300                        # hook headline layer anchor

# Caption style (dynamic-minimalism defaults from research)
CAPTION_FONT_AR = "Geeza Pro"       # swap to Cairo once installed
CAPTION_FONT_EN = "MontserratClip"   # static Black instance, see src/captions.py
CAPTION_FONT_SIZE = 88              # ~13% of 1920 height incl. margins
CAPTION_OUTLINE = 7                 # 5-8px black stroke at 1080p
HIGHLIGHT_COLOR_ASS = "&H0004C2F7"  # #f7c204 yellow in ASS BGR
PRIMARY_COLOR_ASS = "&H00FFFFFF"
MAX_WORDS_PER_CUE = 3               # 2-4 word cues; 3 default
MAX_CHARS_PER_CUE = 22

# Audio targets (standards-grade numbers)
LOUDNORM_I = -14.0                  # integrated LUFS
LOUDNORM_TP = -1.5                  # true peak ceiling
LOUDNORM_LRA = 11.0
MUSIC_BED_DB = -19.0                # nominal start gain; auto-calibrated
BED_BELOW_SPEECH_DB = 19.0          # MEASURED target: bed this far under speech
                                    # (WCAG G56 wants >=20 dB; 18-20 is practice)
DUCK_THRESHOLD = 0.03               # sidechaincompress settings
DUCK_RATIO = 8
DUCK_ATTACK = 50
DUCK_RELEASE = 700

# Encode (research-verified for TikTok/Shorts quality survival)
ENCODE_ARGS = [
    "-c:v", "libx264", "-preset", "slow", "-crf", "17",
    "-maxrate", "16M", "-bufsize", "32M",
    "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
    "-colorspace", "bt709", "-color_primaries", "bt709",
    "-color_trc", "bt709", "-color_range", "tv",
    "-g", "60",
    "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
    "-movflags", "+faststart",
]

# Clip length policy: (min_s, max_s) per variant
LENGTH_REACH = (18, 34)             # TikTok reach sweet spot
LENGTH_MONETIZED = (61, 90)         # TikTok Creator Rewards needs >60s

# Detection
FACE_SAMPLE_FPS = 6                 # detector cadence; interpolate between
SCENE_MIN_LEN_S = 0.6
EMA_ALPHA = 0.12                    # crop path smoothing
DEADBAND_FRAC = 0.025               # ignore face moves < 2.5% of width
