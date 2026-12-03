# clip-machine

Turns a long-form video into short vertical clips that are **scored before they are
rendered**, so the output is a ranked shortlist rather than a pile of files.

Everything runs locally on an Apple Silicon Mac. The only network calls are
transcription-free moment detection (Gemini free tier) and, optionally, publishing.

---

## Why it exists

Commercial clipping tools over-generate: users report discarding most of what they
get, and the "virality score" they ship is unvalidated. This pipeline inverts that.
It produces fewer clips and tells you which ones deserve a posting slot, then
**verifies its own output** rather than trusting the plan that produced it.

On a 71-minute interview it cut 13 clips and reported that 3 were worth posting.
The top-ranked clip scored 42.4% against a 15.9% fourth place: a real cliff, not a
gradient.

---

## The pipeline

```
long video
   │
   ├─ 1  transcribe      faster-whisper, word-level timestamps
   ├─ 2  detect          Gemini reads the transcript, proposes candidate moments
   ├─ 3  refine          re-cuts each candidate against a WIDER window into 1-4
   │                     keep-spans forming one arc with a cold open and a payoff
   ├─ 4  SCORE (gate)    candidates die here; only survivors get rendered
   ├─ 5  segment         face-aware: speech is intersected with runs where a face
   │                     is actually on screen, cuts snap to word gaps
   ├─ 6  reframe         per-scene "seat" lock + active-speaker detection
   ├─ 7  caption         karaoke ASS burned via libass, measured to fit the frame
   ├─ 8  audio           music bed auto-calibrated to sit N dB under speech,
   │                     then two-pass loudnorm to -14 LUFS
   ├─ 9  encode          1080x1920, H.264 High, bt709-tagged, faststart
   └─ 10 VERIFY          re-opens the finished file and samples it 4x/second
```

Step 10 is the point. Several bugs below were caught only because the renderer's
own output was checked rather than its intentions.

---

## Design decisions worth knowing

**Gemini finds moments, it does not track faces.** It samples video at 1 fps, so it
can never produce a smooth crop path. Face tracking is local CV. Scene semantics are
Gemini's job; pixels are MediaPipe's.

**The camera never pans between two people.** Face positions in a scene are clustered
into "seats"; one seat is locked for the whole scene. Detection flicker between two
speakers plus naive smoothing makes the crop crawl across an empty table, which looks
broken. Tracking only engages when the *same* seat genuinely drifts.

**A face must be on screen the whole time.** Program feeds cut to a listener in
profile while the guest keeps talking. Rather than ship that, `segments.py` scans the
source, extracts contiguous face-covered runs, and only builds clips from them.

**Music is calibrated, not set.** A fixed `volume=-19dB` put the bed 47 dB under the
speech: inaudible. The bed's own level and the ducker's gain reduction compound.
`calibrate_bed_gain()` renders voice and ducked music separately, measures the real
separation, and corrects. Verified at 19.0 dB.

**Text is measured, not guessed.** Captions and headlines are laid out by measuring
the real font file with PIL, wrapping to at most two lines and shrinking until they
fit the safe box. ASS `WrapStyle: 0`, never `2` (which disables wrapping and clips
text off-frame).

---

## Traps this code already works around

- **MediaPipe silently returns no detection for a non-contiguous numpy slice.** It
  does not raise. Every crop is passed through `np.ascontiguousarray` first.
- **Short-range face detection misses small faces in wide shots.** When the
  full-frame pass finds nothing, overlapping zoomed strips are re-scanned.
- **ffmpeg's expression parser breaks on deep nesting.** A naive crop path emitted
  one nested `if()` per sample (~130) and exited 234 with "Nothing was written into
  output file". Values are now quantized, run-length collapsed and capped.
- **Homebrew's default ffmpeg has no subtitle filters at all.** `ffmpeg-full` is
  required for libass, and HarfBuzz for Arabic shaping.
- **Arabic karaoke must highlight per word, never mid-word.** A `\k` tag inside a
  connected word breaks letter joining.
- **The `font-montserrat` cask installs only a variable font**, which fontconfig
  resolves as Thin, so libass renders captions far too light and the ASS bold flag
  does not fix it. A static 900 instance is baked with `fontTools.varLib.instancer`
  and renamed to its own family.
- **ffmpeg 8's `ebur128` no longer streams per-frame values** at normal log level, so
  level analysis decodes PCM directly instead.

---

## Setup

```bash
brew install ffmpeg-full yt-dlp python@3.12
python3.12 -m venv .venv
.venv/bin/pip install faster-whisper scenedetect opencv-python mediapipe \
    pysubs2 google-genai python-dotenv numpy pillow fonttools requests
cp .env.example .env     # add your Gemini key
```

Face models download on first use into `models/` (gitignored).

---

## Use

```bash
.venv/bin/python -m src.transcribe input/episode.mp4 small
.venv/bin/python -m src.detect  "work/episode/transcript.json" --campaign
.venv/bin/python -m src.refine  "work/episode/transcript.json" "work/episode/candidates.json"
.venv/bin/python -m src.batch   input/episode.mp4 episode
.venv/bin/python -m src.verify  clips/<clip>.mp4
```

`--campaign` swaps the detector to hunt for tension and opinion rather than general
storytelling.

---

## Publishing

`src/publish.py` posts through a vendor that already holds an audited TikTok client.
This is deliberate: TikTok's App Review Guidelines state *"Apps must not be for
private or personal use"*, so a solo operator cannot obtain Direct Post access, and
self-hosting does not help because the audit attaches to whoever runs the client.

Nothing here browser-automates TikTok. That path does not usually get an account
banned; it gets posts **silently capped at zero views**, which for per-view payouts
is worse than a ban because it is invisible.

`src/host.py` puts rendered clips on GitHub Releases for free, because the
schedulers that publish to TikTok accept media only as a public URL.

---

## Layout

| Path | Role |
|---|---|
| `src/transcribe.py` | word-level transcript |
| `src/detect.py` | Gemini candidate moments (+ `--campaign` prompt) |
| `src/refine.py` | re-cut into an arc with a cold open and a payoff |
| `src/segments.py` | face-aware segment building |
| `src/reframe.py` | seat locking, crop paths, expression emission |
| `src/speaker.py` | active-speaker detection by mouth movement |
| `src/captions.py` | measured text fitting, karaoke ASS |
| `src/music.py` | bed selection, steadiest-window search, fades |
| `src/multicut.py` | jump-cut render + bed gain calibration |
| `src/verify.py` | face coverage check on the finished file |
| `src/batch.py` | end-to-end batch with resumable report |
| `src/package.py` | one posting folder per clip |
| `src/host.py` | free public hosting |
| `src/publish.py` | scheduling adapters |

---

## Licence and content note

The code is yours to reuse. The **source footage is not**: clipping someone else's
video requires permission from the rights holder, and crediting is not a licence.
Platform rules on unoriginal content apply regardless of how a clip is uploaded.
