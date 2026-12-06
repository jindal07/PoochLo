# Demo recording script

One take, about 3 minutes raw, cut down to under 2 minutes afterwards. Speak at your normal pace and leave a one-second pause before each line; the pauses are removed in the edit.

## Before you record

1. **Open the app** with your access link in Chrome on the laptop. Leave `&origin=test` off so the session counts as a real one.
2. **Open Atlas** in a second tab, logged in, on the Work Orders list. You switch to it once, in step 7.
3. **Have the tag ready:** print `backend/tests/fixtures/tag_c2_e47.jpg`, or show it full-screen on your phone, to hold in front of the laptop camera.
4. **Noise:** play machine noise from a phone or speaker placed where the camera can see it. `bench/noise/compressor.wav` is a ready file. Start quieter than you think; raise it once a test question still gets through.
5. **Audio:** use a headset if your screen recorder captures the browser's sound (the agent's voice). If it only captures the microphone, use the laptop speakers at moderate volume instead, or the agent will be silent in the video.
6. **Record a 10-second test first** and play it back: you, the agent and the noise must all be audible, and the glass-box panel must be readable.
7. **Check the camera step once before the real take** (lines 1 and 2). If the app stops reacting to your voice after the camera, tap End, tap Start, and begin from line 2 without the camera.

## The take

Keep the glass-box panel (right side) on screen throughout.

| # | Do | Say | What should happen |
|---|---|---|---|
| 1 | Tap **Start**. Tap the **camera** button. Hold the tag up to the camera | "Yeh fault phir aa gaya hai, kya karun?" | It reads the tag and asks: "C2 pe E-47 dikh raha hai, sahi?" |
| 2 | Put the tag down | "Haan, sahi hai." | It recalls the history (fins cleaned 4 days ago, bearing replaced on 10 November), cites manual section 6.2 and the WhatsApp message, and asks whether lockout-tagout is done |
| 3 | | "Haan, lockout-tagout ho gaya hai." | The LOTO chip turns green and it starts reading the steps |
| 4 | **Interrupt** about 3 seconds into the steps | "Ruko ruko, bearing stock mein hai kya?" | Its voice stops at once. The Barge-in numbers appear in the latency panel. It answers: 3 in stock |
| 5 | | "Work order bana do aur do bearing reserve kar do." | An action card appears and it reads the proposal back. Nothing is written yet |
| 6 | | "Nahi, quantity ek rakho." | The card changes to 1 bearing and it reads back again |
| 7 | After it confirms, switch to the **Atlas tab** and refresh for 3 seconds, then switch back | "Haan, pakka karo." | It says the work order number. The same work order is at the top of the Atlas list |
| 8 | Marathi | "C2 var E-47 aala ki aadhi kaay tapasaycha?" | It answers in Marathi, citing the manual |
| 9 | | "C2 ka bearing wala kaam ho gaya." | It asks for the debrief: cause, what you did, time, any tip |
| 10 | The debrief, in one go | "Fan motor ka bearing ghis gaya tha. Naya bearing laga diya. Pentalis minute lage. Tip: fins saaf karne se pehle fan ko haath se ghuma kar awaaz sun lo." | A fix-note card appears, marked pending approval. If it offers to close the work order, say "Nahi, abhi rehne do" |
| 11 | Tap **End**, then **Start** (the next shift) | "Pichhli shift mein kya hua?" | It briefs you: the job still open, your fix note (not yet approved), and that OF-75 is out of stock |
| 12 | Tap **End**. Stop recording | | |

## If something goes wrong

- **It didn't hear you:** say the line again. Don't restart.
- **It asks something unexpected:** answer briefly and carry on with the next line.
- **It cuts its own answer short:** the speaker is too loud or too close to the microphone. Lower the volume or switch to the headset.
- **A line fails twice:** skip it. Lines 8 and 11 can be dropped without breaking anything.
- **You need a second take:** tell Claude first, so the work order and bearing reservation from the first take are removed and stock is back to 3.

## What not to claim

Tamil and Marathi have not been tested by native speakers, and the noise benchmark and the trial have not been run. Captions and the results card must not say otherwise.

## After recording

Put the raw file in `demo/raw/` and say so. The edit (titles, English subtitles, chapter labels, results and architecture cards) is done in Remotion from `demo/video/`.
