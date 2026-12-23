<img src="docs/icon.png" width="96" alt="">

# Ridegears

Use the shifters on your **Zwift Ride** in **Wahoo SYSTM**.

SYSTM doesn't support Zwift's virtual gears, so in Level mode a Zwift Ride is stuck in one gear. Ridegears is a small Mac app that sits between your bike and SYSTM and adds 24 working gears.

![Ridegears showing gear 14, 212 watts and 88 rpm](docs/level.png)

```
Zwift Ride ─┐
            ├─ Bluetooth ─▶ Mac with Ridegears ─ Bluetooth ─▶ SYSTM on iPad
Trainer ────┘
```

## What you need

- A Mac with Bluetooth and macOS 12.3 or newer, close to the bike
- A Zwift Ride
- A Wahoo KICKR trainer
- SYSTM on another device, such as an iPad ([other apps](docs/other-apps.md) may work too)

Tested with a first-generation KICKR CORE and SYSTM on an iPad. Other KICKR models may work but are untested. If you try one, please [open an issue](https://github.com/jwellner/ridegears/issues) and say how it went.

## Install

1. Download the app for your Mac. Not sure which one you need? Look under **Apple menu, About This Mac**.
   - [**Apple silicon**](https://github.com/jwellner/ridegears/releases/latest/download/Ridegears-Apple-silicon.zip) (chip M1 or newer)
   - [**Intel**](https://github.com/jwellner/ridegears/releases/latest/download/Ridegears-Intel.zip)
2. Unzip it and drag **Ridegears** to your Applications folder.
3. Open it. The first time, macOS blocks it, because the app isn't registered with Apple (that takes a paid developer account). To allow it:
   1. Click **Done** in the warning.
   2. Go to **System Settings, Privacy & Security** and scroll down to the message about Ridegears.
   3. Click **Open Anyway** and confirm.
4. Click **Allow** when it asks for Bluetooth.

**To update**, quit the app, download the new version and replace the old one. macOS will ask you to allow it again.

### Or build it yourself

An app you build on your own Mac opens without that warning.

1. Open **Terminal** and install Apple's command line tools, if you don't have them yet:
   ```bash
   xcode-select --install
   ```
2. Download and build Ridegears:
   ```bash
   git clone https://github.com/jwellner/ridegears.git
   cd ridegears
   ./build-app.sh
   ```
3. The app opens by itself. Click **Allow** when it asks for Bluetooth. You'll find it in the Applications folder inside your home folder.

To update, quit the app, then run `git pull` and `./build-app.sh` in the same folder.

## Ride

1. Close Zwift and the Wahoo app on all your devices, so they don't hold on to the trainer.
2. Open Ridegears. Pedal to wake the trainer, and press any button on the Zwift Ride.
3. In SYSTM, open **Devices** and connect **KICKR GE**. Don't connect your real trainer.
4. Set KICKR GE to **Level** and shift.

The right shifter makes it harder and the left one makes it easier. The up and down arrow keys on the Mac work too.

> **Gears do nothing in ERG mode.** There, the trainer holds the target watts whatever gear you're in. Ridegears turns the gear number grey to show this.

Something not working? See [Troubleshooting](docs/troubleshooting.md).

## More

- [Using other apps than SYSTM](docs/other-apps.md)
- [How it works](docs/how-it-works.md)
- [Developing and testing](docs/development.md)

## Credits and license

The Zwift Ride and KICKR protocol details come from [qdomyos-zwift](https://github.com/cagnulein/qdomyos-zwift) by Roberto Viola, which supports far more equipment. Bluetooth runs on [Bleak](https://github.com/hbldh/bleak), and the window on [pywebview](https://github.com/r0x0r/pywebview).

Licensed under [GPL-3.0](LICENSE). Ridegears is a hobby project and isn't made or endorsed by Zwift or Wahoo.
