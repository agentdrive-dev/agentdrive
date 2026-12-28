Install AgentDrive so this Muse agent can use the vehicle.

Clone or download https://github.com/agentdrive-dev/agentdrive.
Read README.md, DISCLAIMER.md, and SECURITY.md.
Show the disclaimer and the security reminder in full, then stop and wait.
Do not install anything until I reply in a later message with the acceptance sentence.

After I accept, install from the repository root with bash setup/install.sh --adapter muse.
Git Bash can run that script on Windows. If the shell is PowerShell only, run python -m pip install -e ., set the variables below, and run python -m core adapter install --adapter muse.
Building tesla-control still needs Go 1.23 or newer. Its Bluetooth path does not support Windows. Internet commands are what AgentDrive uses.
The config home is $AGENTDRIVE_HOME when that variable is set.
Otherwise use ~/.config/agentdrive on macOS and Linux, and C:\Users\<you>\.config\agentdrive on Windows.

Point AgentDrive at the existing private key file and the existing Tesla OAuth token file.
Do not generate a new key. Do not paste the key or the tokens into chat. Do not copy them into the git checkout.
Set AGENTDRIVE_KEY_FILE, or set key_file in $AGENTDRIVE_HOME/runtime.yaml.
A placeholder key path is C:\Users\<you>\agentdrive-key\private-key.pem. Replace <you> and use the real file.
Set AGENTDRIVE_TOKEN_FILE, or set token_file in that same runtime.yaml, to the existing token file.
Copy config/runtime.example.yaml to see both fields.

Sharing a key that is already paired with another agent is supported. You do not pair a second key for that case.
The security trade-off: one private key file can sign vehicle commands for every agent that can read it, together with a valid token, inside the scopes that were approved. Trust every agent that can read the file. Keep a single copy, limited to my user. A second copy is a second secret.
The token file rotates when it is refreshed. Point at the existing file. A second token copy stops working after the next refresh. Two agents refreshing the same file can invalidate each other, so use one writer.

Then run `agentdrive doctor` and a read-only vehicle status check before any command.
The read-only check is `agentdrive check`. It does not wake a sleeping vehicle and it does not send a command.
Do not flash, lock, unlock, or change climate or charging until doctor and that check have finished.

On install, schedule a routine that runs `agentdrive check --json` every 30 minutes.
The check does not wake a sleeping vehicle.
Exit 0 means there is nothing new to report, including when the vehicle is asleep and when the same alerts are still active.
Exit 1 means a new alert. Notify only when the exit code is 1.
The same alert stays quiet until it clears and later returns.
Do not schedule unlock, turning sentry off, the trunk, the front trunk, the windows, remote start, a charging change, or a departure schedule change on that routine.
Do not put `agentdrive report` or `agentdrive history due` on that health-check loop.
AgentDrive does not run that job and does not install cron.

Then read `agentdrive report-schedule`. The default is 07:30 local time and enabled.
Create one daily job at that time that runs `agentdrive history due` and send me that usage briefing.
On Monday send the previous week, on the 1st the previous month, and on 1 January the previous year.
Every other morning send the previous day. When a weekly, monthly, or yearly briefing prints a Chart path, attach that PNG. The Dashboard path is a local HTML file. Do not upload the history database.
If I ask whether the battery is enough for a trip, run `agentdrive advice trip <km>`. If I ask about charging habits or cheap hours, run `agentdrive advice charge`. Save home tariff hours with `agentdrive tariff set` when I give you the times. Advice does not change the car. A charging change still needs my confirmation.
`agentdrive report` is the live snapshot when I want the car's current status, including the skip line when the vehicle is asleep.
If I later ask for a different time, run `agentdrive report-schedule set HH:MM` and update the job.
If I ask to turn the briefing off, run `agentdrive report-schedule disable` and remove the job.
AgentDrive stores the time and does not run in the background.
The same daily job is used for every shell-capable AI agent.
Keep every secret in the config home or in the existing key and token files.
If several cars are on the account, ask for a nickname for each and pass `--car <nickname>`. With one car, do not. A confirmation then names the car, for example `I confirm unlock on daily`.
If a family member asks for unlock, a charging change, or the external speaker, run it with `--as <handle>` and relay the pending-request text to the owner. The owner approves with `agentdrive request approve <id>`. Do not approve it yourself. Boombox plays one sound and stops. Quiet hours are 00:00-06:00 local time unless the owner changes them. Do not pass `--override` for a family member.
