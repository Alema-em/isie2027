# DHT_disturb

Labelled disturbances, power-offs, and a short overlap. Not the 10-hour quiet run.

Write each event as it happens: start time, stop time, zone, what you did, reference-meter T/RH.

Labelling rule, decided before replay. An excursion is a logged heat window whose mean temperature is at least 30 °C. A later stretch with temperature below 30 °C and RH at or above 99 % is sensor saturation, not an excursion. The zone 3 breath check is not an excursion. Dispatches during saturation are counted separately, for every policy.

Times are UTC. Local is UTC+4.

- 22:30–22:52 hands-off, all three powered (zone 1 charger, zones 2 and 3 laptop USB). No seq gaps, no reboots, no failed reads.
- Zone 1 stayed 21.4–21.5 °C, 48.6–48.9 % RH.
- Zone 3 breath check, not a protocol disturbance: operator blew on the sensor. Humidity rose 22:45:58–22:49:33, peak 23.3 °C / 75.4 % RH at 22:46:23, back near 22.8 °C / 50 % RH by 22:51. Zone 2 only twitched to 52.6 % RH around 22:47.
- 22:56 zone 1 heat ON. Hot mug a few centimetres from the DHT11. Zones 2 and 3 left alone. No reference meter.
- 23:00 zone 1 heat OFF (operator said done). Peak 40.8 °C / 100 % RH at 23:00:14. Crossed 30 °C or 70 % RH from 22:58:23; still 33.2 °C / 100 % RH at 23:00:49 while cooling. One missing seq (494 to 496) during the rise. Zones 2 and 3 stayed near 22 °C / 49–52 % RH.
- 23:03 zone 2 heat ON. Same hot mug near the zone 2 DHT11 only. Zones 1 and 3 left alone. No reference meter.
- 23:06 zone 2 heat OFF. Peak 43.8 °C / 100 % RH at 23:06:13. Crossed 30 °C or 70 % RH from 23:03:23; still 42.5 °C / 100 % RH at 23:06:18. No missing seq, no failed reads. Zone 3 stayed near 22.6 °C / 49 % RH. Zone 1 was still drying from the first test and reached 22.1 °C / 51.6 % RH by 23:06:19.
- 23:10 overlap heat ON. Zones 1 and 2 heated together. Zone 3 left alone. No reference meter.
- 23:14 overlap heat OFF. Zone 1 peak 48.7 °C / 100 % RH at 23:14:06. Zone 2 peak 42.7 °C / 100 % RH at 23:12:03. Both at or above 30 °C from 23:12:18 through 23:15:08. Zone 3 stayed 22.5 °C / 49 % RH. Zone 1 had a few out-of-order seq numbers around 23:10:28–23:11:07. Zone 2 had no gaps. Zone 3 missed one seq at 23:13.
- 23:17 zone 1 heat ON again, for a power-off during the excursion. Mug on zone 1 only. Zones 2 and 3 stay powered.
- 23:19:10 zone 1 power OFF (charger unplugged) while the mug stayed on the sensor. Last packet before silence: 40.4 °C / 100 % RH, seq 711, boot 10.
- 23:21:06 zone 1 power back. Silence 116 s. Boot 11, seq restarted at 0. First packet 37.8 °C / 100 % RH, so the excursion was still on. Zones 2 and 3 kept posting.
- 23:21:51 zone 1 power OFF a second time, mug still on the sensor. Last packet 38.1 °C / 100 % RH, seq 9, boot 11.
- 23:23:48 zone 1 power back. Silence 117 s. Boot 12, seq restarted at 0. First packet 39.9 °C / 100 % RH. Still hot at 23:24:08 (41.2 °C). Zones 2 and 3 kept posting.
- 23:24 zone 1 mug OFF. Board stays powered so it can cool before the post-excursion unplug. Temperature back to 22.5 °C by 23:26:33. Humidity still pegged at 100 % RH (sensor still wet).
- 23:27:03 zone 1 power OFF after the mug was removed. Last packet 21.5 °C / 100 % RH, seq 39, boot 12. Temperature had recovered; humidity still pegged.
- 23:28:58 zone 1 power back. Silence 115 s. Boot 13, seq restarted at 0. First packet 19.8 °C / 100 % RH. Zones 2 and 3 kept posting. This closes the three power-offs: two during heat, one after.

Role of this file: development session and fitting set for the excursion temperature model. Relative humidity is saturated, so the fit uses temperature only. Policy numbers from this session do not go into the results table. The normal model is fitted later on the quiet Pi file. Evaluation is the Pi disturbance block.

Old laptop receiver: left running so this drying tail stayed in the file. It was not restarted onto the new gateway code. Stopped 2026-12-08T01:08:08Z. Last packet remains 2026-12-08T00:22:14Z. The csv logs were not edited. DHT_disturb is closed.

Pi-block labelling, for the next session: unplug only after the zone is already at or above 30 °C, keep the heat on for the whole silence, and write heat and unplug times as they happen. Hold each heat above 30 °C for at least 5 decision steps. If that fails, mark those minutes unlabelled.
