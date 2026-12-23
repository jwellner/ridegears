# Troubleshooting

The line at the bottom of the window tells you what Ridegears is waiting for.

| Problem | Try this |
|---|---|
| Shifting does nothing | Check that KICKR GE is set to **Level** in SYSTM, not ERG. If it is, choose **Alternative** under Settings, Gear method. |
| macOS won't open the app | Follow step 3 under [Install](../README.md#install). |
| Nothing is found after an update | In System Settings, Privacy & Security, Bluetooth, turn Ridegears off and on again. Then reopen the app. |
| Trainer isn't found | Pedal to wake it. Close Zwift and the Wahoo app on every device. If that doesn't help, unplug the trainer for 10 seconds. |
| Zwift Ride isn't found | Press a button on the handlebar. Close Zwift and Zwift Companion. |
| KICKR GE isn't in SYSTM | Wait until the Trainer light is green, then close SYSTM completely and open it again. It may be listed under your Mac's name. |
| SYSTM connects but shows no power | Remove KICKR GE in SYSTM, turn Bluetooth off and on on that device, and connect again. |
| Every gear is too heavy or too light | Count the teeth on your chainring and rear cog, and enter them in Settings. |
| "Bluetooth is blocked" | Allow Ridegears in System Settings, Privacy & Security, Bluetooth. Then reopen the app. |
| Resistance feels odd in other apps | Open Ridegears, wait for the trainer to connect, and quit. That resets the trainer's wheel size to 2070 mm. |
| The build stops | Read the last lines in Terminal. The full output is in `build.log`. |

Still stuck? Click **Settings**, then **Copy log**, and paste the log into a [new issue](https://github.com/jwellner/ridegears/issues/new). Say which trainer you have and what you run SYSTM on. The log contains Bluetooth messages, your trainer's name and the path of the log file, which includes your Mac user name. Remove that if you'd rather not share it.
