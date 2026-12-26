# Building Mac Map with Claude Code

Mac Map is designed so you can clone it and ask Claude Code to build and tailor it. [`CLAUDE.md`](../CLAUDE.md) gives Claude the rules (offline, no deleting without Touch ID, no personal data in commits) and the test steps.

## Steps
1. Install the Command Line Tools if you haven't: `xcode-select --install`.
2. Clone and open the folder:
   ```bash
   git clone https://github.com/<your-username>/mac-map.git
   cd mac-map
   claude
   ```
3. Ask:
   > Build and install Mac Map on this Mac. Set up config/places.json for my folders.

Claude will look at the names of your top-level folders, ask which ones matter, write `config/places.json`, run `./install.command`, and walk you through Full Disk Access.

## Prompts that work well
- "Add my `~/Work` folder to search and call it Work."
- "My external drive is called Backup. Add it and mark the Family folder as the only copy."
- "Treat `~/Code` as my project folder."
- "Change the accent colour to green, but keep it as sparing as it is now."
- "Add a filter for audio files in Search."
- "Test the engine with sample files in /tmp and show me the results."

## Things Claude should refuse here
- adding cloud sync, analytics or an AI API
- deleting files directly instead of moving them to the Trash
- skipping Touch ID for clean-ups
- committing your `config/places.json` or screenshots of your real files
