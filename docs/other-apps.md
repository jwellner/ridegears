# Using other apps

Ridegears is made for SYSTM, and that's the only app it has been tested with. Other apps will probably work too, because Ridegears looks like an ordinary Bluetooth KICKR to them. Hills keep working: the app sets the slope, and your gear is applied on top.

## What the app needs

- It connects to a Bluetooth smart trainer and controls the resistance.
- It uses slope, level or resistance mode. Gears do nothing in ERG mode.
- It runs on **another device** than Ridegears, such as an iPad, phone or Apple TV. A Mac can't connect to its own Bluetooth signal.

## Where it makes sense

| App | Use Ridegears? |
|---|---|
| Wahoo SYSTM | Yes, tested |
| Apps without virtual gears, such as route video apps | Worth trying, untested |
| Rouvy, MyWhoosh, TrainingPeaks Virtual | Try their own virtual gears first. Using both stacks two sets of gears. |
| Apps used mostly in ERG mode, such as TrainerRoad | Little benefit |
| Zwift | No, the Zwift Ride's gears already work there |

## Try it

1. Close SYSTM and any other app that uses the trainer.
2. Open Ridegears and wait until the Zwift Ride and Trainer lights are green.
3. In the other app, connect to **KICKR GEARS**, not your real trainer. The app may shorten the name or show your Mac's name instead.
4. Ride a hilly route. Check that shifting changes the resistance, and that hills still get heavier.

Ridegears mentions SYSTM in its window whichever app you use. The SYSTM light turns green when any app connects.

Did it work, or not? Please [open an issue](https://github.com/jwellner/ridegears/issues/new) with the name of the app, the device it runs on and your trainer, so it can be added to the table.

## An app on the same Mac

The Terminal version, `./start.sh`, also announces the trainer over the network. That may work with apps that support Wahoo Direct Connect. It has only been tested with a simulated trainer.
