# Arkon AC-75 Rotary Screw Air Compressor: Operation and Maintenance Manual

Document AK-75-OM, Rev. 4, March 2025. Applies to: C1, C2.

SIMULATED document. "Arkon" and the AC-75 are fictional; this manual was written for the PoochLo prototype.

## 1. Overview and specifications

The AC-75 is a 75 kW oil-injected rotary screw compressor with a maximum working pressure of 13 bar. Normal discharge temperature is 75 to 95 °C. The controller trips the machine at 110 °C and shows E-47.

The oil cooler and aftercooler share one radiator block, cooled by two fan motors, M2A (left) and M2B (right), 0.75 kW each. Each fan motor has a drive-end bearing 6205-2RS, part number BRG-6205. The main drive uses one A42 belt, part number BLT-A42. The oil filter element is part number OF-75. Oil capacity is 38 litres.

## 2. Safety

### 2.1 General

Only trained maintenance staff may open guards or panels. Wear safety glasses and gloves. The discharge pipe and oil cooler stay hot for up to 30 minutes after a stop.

### 2.2 Lockout-tagout before any maintenance

The compressor stores electrical energy and compressed air. This section is the safe way to remove both.

Do this before removing any guard or opening any panel, however short the job:
1. Stop the compressor from the controller and wait for the run-down to finish.
2. Switch the main isolator Q1 to OFF and fit your own padlock and tag.
3. Close the discharge valve V3.
4. Open the vent valve V5 and wait until gauge PG1 reads 0 bar.
5. Wait 5 minutes for both cooler fans to stop completely.
6. Press START to prove the machine will not run, then test for absence of voltage at the motor terminals.

The emergency stop button is not an isolation device. The cooler fans can start without warning while Q1 is ON.

## 3. Daily checks

Check oil level in the sight glass with the machine stopped for 10 minutes: it should be between the two marks. Check the controller for stored alarms. Look at the cooler block: dust on the fins is the first sign of rising discharge temperature. Listen for a change in fan or belt noise.

## 4. Maintenance schedule

Every 500 hours: blow out the cooler fins with dry air from the inside outwards. Every 2,000 hours: replace the oil filter OF-75 and check belt tension. Every 4,000 hours: change the oil and inspect both fan motor bearings. Every 8,000 hours: replace the drive belt BLT-A42.

## 5. Torque values

| Fastener | Size | Torque |
|---|---|---|
| Fan guard bolts | M8 | 20 N·m |
| Fan motor mounting bolts | M10 | 45 N·m |
| Fan hub set screw | M6 | 9 N·m |
| Belt guard bolts | M8 | 20 N·m |
| Motor base bolts | M12 | 80 N·m |
| Oil filter element | n/a | Hand tight, then three quarters of a turn |

## 6. Troubleshooting

### 6.1 E-12 Low oil pressure

E-12 appears when oil pressure stays below 1.8 bar for 5 seconds while running. Causes, most likely first: a clogged oil filter OF-75; low oil level; a stuck oil pump relief valve. Topping up oil clears the alarm only if the level was actually low. If E-12 returns within a few days of a top-up, replace the oil filter (section 7.2) and check the relief valve.

### 6.2 E-47 Discharge over-temperature

E-47 trips the machine when discharge temperature exceeds 110 °C. Causes, most likely first:
1. Cooler fins blocked with dust.
2. A cooler fan not reaching full speed because its motor bearing is worn. This is the usual cause when E-47 returns within a week of cleaning the fins.
3. Oil level low.
4. Thermostatic valve stuck closed.
5. Ambient temperature above 45 °C.

Check, with the machine locked out: spin each fan by hand. It should turn freely for at least three turns with no noise. A fan that feels rough, tight or noisy has a worn bearing. Replace it as described in section 7.1. Cleaning the fins will not cure a slow fan.

### 6.3 E-31 Belt slip

E-31 appears when the measured airend speed falls more than 4% below the motor speed. Causes: belt tension low; belt worn or glazed; pulleys misaligned. Re-tensioning a glazed belt gives a few days at most. If E-31 returns, replace the belt and align the pulleys (section 7.3).

## 7. Procedures

### 7.1 Replacing a cooling fan motor bearing (M2A or M2B)

PROCEDURE FOR: E-47
HAZARD: electrical

Time about 45 minutes. Parts: one bearing BRG-6205 per motor. Tools: 13 mm and 17 mm spanners, bearing puller, torque wrench.
1. Complete lockout-tagout as in section 2.2.
2. Remove the four M8 fan guard bolts and lift off the guard.
3. Loosen the M6 set screw and pull the fan off the motor shaft.
4. Disconnect the motor cable in the terminal box and mark the three phases.
5. Remove the four M10 mounting bolts and lift the motor out.
6. Remove the drive-end cover, pull the old bearing and fit the new BRG-6205 with the sealed side outwards.
7. Refit the motor. Tighten the M10 mounting bolts to 45 N·m.
8. Refit the fan. Tighten the M6 set screw to 9 N·m. Spin the fan by hand: it must turn freely.
9. Refit the guard. Tighten the M8 bolts to 20 N·m. Reconnect the cable in the marked order.
10. Remove your lock and tag, run the machine and confirm the fan turns towards the cooler and discharge temperature settles below 95 °C.

### 7.2 Replacing the oil filter OF-75

PROCEDURE FOR: E-12
HAZARD: pressure

Time about 30 minutes. Parts: one oil filter element OF-75.
1. Complete lockout-tagout as in section 2.2. Confirm PG1 reads 0 bar: the oil circuit is under receiver pressure.
2. Place a tray under the filter housing.
3. Unscrew the old element with a strap wrench.
4. Oil the seal of the new element lightly and screw it on hand tight, then three quarters of a turn.
5. Check the oil level and top up to the upper mark.
6. Run for 5 minutes and check for leaks. Oil pressure should read 2.5 to 3.5 bar.

### 7.3 Replacing and tensioning the drive belt BLT-A42

PROCEDURE FOR: E-31
HAZARD: electrical

Time about 40 minutes. Parts: one belt BLT-A42.
1. Complete lockout-tagout as in section 2.2.
2. Remove the four M8 belt guard bolts and the guard.
3. Loosen the four M12 motor base bolts and slide the motor towards the airend.
4. Fit the new belt. Never lever a belt over a pulley.
5. Slide the motor back until the belt deflects 12 mm under thumb pressure at mid-span.
6. Check pulley alignment with a straight edge: within 1 mm.
7. Tighten the M12 motor base bolts to 80 N·m. Refit the guard at 20 N·m.

## 8. Parts list

BRG-6205: bearing 6205-2RS, fan motor drive end. BLT-A42: drive belt A42. OF-75: oil filter element.
