# Draft: LinkedIn post (for review, not posted)

Images: media/social/card_01.png to card_05.png (2400 x 1256), in that order, or carousel.pdf as a
document post. Every number below is in results/gate3/report.md, results/gate3/investigation.md,
results/gate3/noise_x2/report.md or results/gate2/report.md.

---

Can a small robot tell you which motor is wearing out, before it overheats?

I've been working on that question with Microduck, the small open-source walking robot from Pollen
Robotics. It has 15 servo motors, and nothing in its software yet predicts when one of them is
wearing out.

Everything here is a simulation. The robot walks with its own walking software in a physics
simulator, and I gave every motor a simple heat model. Then I built a detector that checks each motor
against what it should be doing: how much current it draws, how well it follows its commands, how
far and how fast it moves, and whether it gets hotter than its current explains.

To test it, I ran 330 simulated runs of 15 minutes. Most of them hid one fault that started at a
random time: extra weight, more friction, a stuck joint, loose gears, or a motor that can't get rid
of its heat. I set the alarm levels on 140 runs and kept the other 190 for the final test.

What came out:
- My detector caught 90 of 150 faults, half of them within 10 seconds. A plain 60 °C temperature
  alarm caught 11.
- But it also raised 20 false alarms in 12.4 hours, about one every 37 minutes. Before testing I had
  written down a limit of one every 2 hours. So it failed my own test.
- 18 of those 20 false alarms came from one healthy knee whose heat reading sat right on the alarm
  line.
- When I doubled the sensor noise, it stopped working: 189 false alarms, and 1 fault caught.

So it isn't a working monitor yet. Its alarm levels depend on heat and noise values I could only
guess. The next step is one temperature and current log from a real Microduck.

The code, the reports and a replay page where you can watch every test run and every false alarm
are open: (link)

Thanks to Pollen Robotics for an open robot you can actually do this with, and to Rhoban for their
servo motor model.

#robotics #simulation #conditionmonitoring #MuJoCo #opensource

---

Notes for review:
- The post links the repository, which is private now: making it public is your call.
- Image 1 shows the desktop app with Pollen Robotics' duck meshes (CC BY-NC-SA 4.0); the credit line
  is on the image, and the licence allows non-commercial use with credit.
- The video (media/video/microduck_joint_health_explainer.mp4, 90.0 s) can go with the post or into
  the README; uploading it anywhere is publishing, so it waits for your OK.
