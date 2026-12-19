# Draft: upstream issue for pollen-robotics/microduck_rl (for review, not posted)

Target: an issue first, no PR. If the maintainers want the change, a small PR against `develop`,
with the trailer `Assisted-by:` on AI-assisted commits (their rule), not `Co-Authored-By:`.

---

**Title:** Proposal: optional `--thermal` for `duck-body`, servo temperatures from a per-servo heat model

**Body:**

`duck-body` reports every servo at a constant temperature: `slow_sensors()` returns
`NOMINAL_TEMP_C = 32.0` for all joints (`src/mjlab_microduck/sim/body_server.py`, at 5cb94ac). So
`robotctl health`, the hottest-servo report and the vet book's time-above-60 °C counter never move
when the daemon runs against the simulated body.

I would like to propose an opt-in flag, `duck-body --thermal`, that replaces the constant with one
thermal node per servo:

    C dT/dt = P_heat - (T - T_air) / R_th

with `P_heat` the copper loss `(motor torque / kt)^2 * R` from the BAM parameters already in
`params/xl330*/m6.json`, plus the friction heat. Temperatures would be reported in whole degrees, as
the XL330 does. Without the flag nothing changes.

The main objection is already written in `body_server.py`: the simulated current is a stand-in, and
amps from a simulated torque would be a fiction with a unit. The same applies here, and I would keep
the flag and its docs honest about it:

- The heat is an estimate. C and R_th are assumptions: in my runs C = 13.5 J/K (the XL330's 18 g at
  an assumed 0.75 J/(g K)) and R_th = 24 K/W (about 42 cm^2 of case at an assumed 10 W/(m^2 K)), so a
  time constant of 324 s. A 30 % error in R_th moves every steady temperature by 30 % of its rise
  above the air.
- What it does give: a temperature that rises with load and falls at rest, so the health report, the
  60 °C counter and anything built on them can be exercised in simulation, without claiming to match
  a real servo.

Context: I built a simulation-only study of servo condition monitoring on Microduck
(link to the repository). With this model, walking at 0.3 m/s settles the right knee at 50.7 °C
at the assumed parameters (43.0 to 58.4 °C with C and R_th at +/-30 %), and no healthy scenario
reaches 70 °C. Whether those numbers are close
to a real duck is exactly what I cannot check.

So, a question as much as a proposal: **could anyone share a `robotctl endurance` log** from a real
Microduck? With the hottest and mean servo temperatures over time, R_th and C could be fitted instead
of assumed, and the flag would be much less of a guess.

If this is welcome, I can open a small PR against `develop` (one module, the flag, a test of the
energy balance). If you would rather keep the body free of modelled quantities, that is a fine
answer too.

---

Facts checked against the local clone at 5cb94ac: `duck-body = "mjlab_microduck.sim.body_server:main"`
(pyproject.toml), `NOMINAL_TEMP_C = 32.0` and `slow_sensors()` (body_server.py lines 104 and 341),
the stand-in comment on the currents (body_server.py line 315). Numbers from results/gate2/report.md.
