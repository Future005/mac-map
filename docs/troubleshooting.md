# Troubleshooting

**The installer says Terminal needs Full Disk Access.**
Your clone is in a protected folder (Desktop, Documents, Downloads). Turn on Terminal in System Settings → Privacy & Security → Full Disk Access, quit Terminal with ⌘Q (closing the window isn't enough), and run the installer again. Or clone into `~/Developer`.

**Mac Map shows the Full Disk Access card.**
Follow the four steps, turn on **Mac Map**, then click **Check again**. If you rebuilt the app, macOS may treat it as new: turn it off and on again in the list.

**"Python 3 wasn't found" or the build fails.**
Run `xcode-select --install`, then the installer again. Build details: `~/Library/Logs/macmap-build.log`.

**The window says Mac Map couldn't start.**
Mac Map menu → Show Log (`~/Library/Logs/macmap.log`). A common cause is another program on port 8765: `lsof -i :8765`.

**Touch ID doesn't appear.**
Touch ID or a Mac password must be set up. Clean-ups only work in the app window, not in a web browser, by design.

**My edits to places.json didn't show up.**
Choose Mac Map → Restart. Check it's valid JSON: `python3 -m json.tool config/places.json`.

**Search inside documents finds nothing.**
That uses Spotlight. Check the folder isn't excluded in System Settings → Spotlight → Search Privacy.

**A file I just added isn't in search.**
Changes arrive within a few seconds through FSEvents. If it's still missing, click Rescan.

**Start completely fresh.**
Quit Mac Map and delete `~/Library/Application Support/MacMap`. The next launch rebuilds the index. History is lost.
