# How it works

Ridegears is a Bluetooth go-between. To the trainer and the Zwift Ride it acts as the training app. To SYSTM it acts as the trainer.

1. **It copies the trainer.** Ridegears reads the trainer's standard Bluetooth services and offers the same ones to SYSTM as "KICKR GEARS". SYSTM shortens that to "KICKR GE". The trainer's firmware update service is left out on purpose.
2. **It passes everything on.** Power and cadence go from the trainer to SYSTM, and commands go back.
3. **It adds the gears.** The Zwift Ride only reports button presses. Ridegears keeps track of the gear and tells the trainer how heavy it should feel.

## The two gear methods

- **Standard** changes the wheel size the trainer calculates with. A bigger wheel acts like a harder gear.
- **Alternative** leaves the wheel size alone, and scales the slope, rolling and wind resistance that SYSTM asks for.

There are 24 gears, with ratios from 0.75 to 5.49. The chainring and cog sizes in Settings tell Ridegears the real ratio of your bike, so it can work out the difference.

In ERG mode, Ridegears remembers your gear but sends nothing. The gear takes effect when you switch to Level.

## SYSTM on a Mac or Windows PC

SYSTM on a computer can also connect to trainers over the network. The Terminal version, `./start.sh`, announces the trainer that way as well as over Bluetooth. This route has only been tested with a simulated trainer.
