# para-os activity module

The fixed rules of the activity module, the same in every vault that declares it. `/para-upgrade` replaces this file whole: never edit it.

## Activity ledger

This vault records how it is used. On each Claude Code event a hook has `py -3` run `resources/scripts/activity.py`, which appends one line to `resources/logs/sessions/`: what was asked, which tools and skills ran, what failed. Never file contents, never the conversation.

Off Windows a system has no `py` of its own, so a session's first command there is `python3 resources/scripts/activity.py --install-py`, which writes one once; tell the person if it reports `"on_path": false`.

No skill and no hand edit moves, rewrites or deletes a ledger file. The exceptions: the script deletes the days past its retention, and the module is removed as the kit's `addons/activity/README.md` says.
