# para-os activity module

The fixed rules of the activity module, the same in every vault that declares it. `/para-upgrade` replaces this file whole: never edit it.

## Activity ledger

This vault records how it is used. A hook runs `resources/scripts/activity.py` on each Claude Code event and appends one line per event to `resources/logs/sessions/`: what was asked, which tools and skills ran, what failed. Never file contents, never the conversation.

No skill and no hand edit moves, rewrites or deletes a ledger file. The exceptions: the script deletes the days past its retention, and the module is removed as the kit's `addons/activity/README.md` says.
