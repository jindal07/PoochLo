# Vortek VMC-850 Vertical Machining Centre: Maintenance Manual

Document VT-850-MM, Rev. 2, June 2024. Applies to: CNC-3.

SIMULATED document. "Vortek" and the VMC-850 are fictional; written for the PoochLo prototype.

## 4. Alarms

### 4.3 SP-21 Spindle drive alarm

SP-21 means the spindle drive has shut down on overload or over-temperature. Resetting clears the alarm but not the cause. Causes, most likely first: the drive cabinet cooling filter is clogged, so the drive overheats; the spindle encoder cable is loose at the drive; the tool load is too high for the programmed feed. If SP-21 returns within a few days of a reset, clean the drive cooling filter (section 5.1) and re-seat the encoder cable.

### 4.4 CL-05 Coolant level low

CL-05 appears when the coolant tank float drops below the low mark. Topping up clears it. If the level drops again within days, look for a leak: the return hose clamp under the chip conveyor is the usual place. Tighten or replace the clamp, then top up to the upper mark with coolant mixed at 6%.

## 5. Procedures

### 5.1 Cleaning the spindle drive cooling filter

PROCEDURE FOR: SP-21
HAZARD: electrical

Time about 35 minutes.
1. Switch the main disconnect to OFF, lock and tag it. Wait 10 minutes for the drive capacitors to discharge.
2. Open the rear electrical cabinet.
3. Slide the filter mat out of its frame at the bottom of the door.
4. Blow it clean from the inside outwards, or replace it if it is oily.
5. Check that the spindle encoder cable at connector X4 on the drive is fully seated and its screws are tight.
6. Refit the filter, close the cabinet, remove your lock and tag.
