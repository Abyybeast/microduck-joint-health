# Draft: LinkedIn post (for review, not posted)

Images: media/social/card_01.png to card_05.png (2400 x 1256), in that order, or carousel.pdf as a
document post. Every number below is in results/gate3/report.md, results/gate3/investigation.md or
results/gate2/report.md.

---

Can a small robot tell you which joint is wearing out, before it overheats?

I have been working on that question with Microduck, Pollen Robotics' open-source biped: 15 small
servos, and today the only protection is the servo's own temperature limit.

In simulation only (MuJoCo, Rhoban's BAM servo models, Pollen's own walking policy), I gave every
servo a heat model and built a detector that compares what each servo does with what it should do:
current, tracking, travel, speed and heat that the current cannot explain.

Then I tried to break it: 330 runs of 15 minutes, five faults (overload, friction, a jam, backlash,
poor cooling), thresholds tuned on 140 runs and every result taken from the other 190.

What came out:
- The model-based detector caught 90 of 150 test faults, median 10 s after they started. A plain
  60 °C alarm caught 11.
- But it raised 20 false alarms in 12.4 hours. My limit, written down before I opened the test runs,
  was 0.5 per hour. It got 1.61. So the gate I set for myself failed.
- 18 of those 20 came from one healthy knee whose heat channel sat right on its threshold.
- With twice the sensor noise I assumed, it falls apart completely.

So this is not a finished monitor. It is a clear picture of where the hard part is: the thresholds
depend on heat and noise parameters that I could only assume. The next step is real data, one
endurance log from a real Microduck.

Everything is open: code, the 330-run data set definition, the reports and a replay page where you
can watch each test run and every false alarm. (link)

Thanks to Pollen Robotics for an open robot you can actually do this with, and to Rhoban for BAM.

#robotics #simulation #conditionmonitoring #MuJoCo #opensource

---

Notes for review:
- The post links the repository, which is private now: making it public is your call.
- Image 1 shows the console with Pollen Robotics' duck meshes (CC BY-NC-SA 4.0); the credit line is
  on the image, and the licence allows non-commercial use with credit.
- The video (media/video/microduck_joint_health_explainer.mp4, 80.7 s) can go with the post or into
  the README; uploading it anywhere is publishing, so it waits for your OK.
