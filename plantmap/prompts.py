"""What Claude is asked to do. The same text works as an MCP prompt in Claude Code and in recorded runs."""

RULES = """You work next to an engineer who is on site at a plant. You reach the plant only through the plantmap tools.
Write for someone who is not a native speaker and reads fast: short sentences, everyday words, no jargon without a plain name.
Never state something as fact unless a file or the data shows it. If you can't tell, say so."""

MAP = """Build the map of signals for this case. Don't solve the problem yet.

1. Call open_case. Read the files that say what the signals mean.
2. Start from the problem and work backwards. What could cause it? What would show it? Stop when a signal doesn't help with this problem.
3. Suggest the things: real equipment as well as signals. At most 12, fewer is better.
4. Suggest the links between them, at most 14. Every link needs proof from a file or from the data. Where a link says that one thing sets off another, check the timing in the data.
5. Use ask_person for facts that are in no file, at most 2.

Map one machine of each kind. If several recordings come from the same kind of machine, the same map covers all of them, because the signal names are the same. So a thing on the map is "Hot water tank", not "Tank at station 3", and what one of them did on some day belongs in the proof, not in the name or the claim.
Every thing should have at least one link. Physical flow and cause should run from source to effect, so the map reads from left to right.
Also suggest a link when the data looks like it but you aren't sure, and say what speaks against it. The engineer decides.
You can't approve anything. When the map is ready for review, stop and answer with one short sentence."""

INVESTIGATE = """An engineer has reviewed the map. Now solve the problem.

1. Call open_case. Only approved things and links count as known. Read the notes on anything that was rejected.
2. Investigate with query. Test the obvious answer, then look for what speaks against it. Check for gaps, frozen readings and other traps in the data before you trust a pattern.
3. Make one to three charts with add_chart. Each should show one point at a glance.
4. Publish one insight with publish_insight. The title is the answer to the problem in one short sentence.

The page needs, in this order: the answer in one or two sentences (don't repeat the title), the proof with your charts, what you can't tell from this data, and what to do next (who checks what on site).
If there are several findings, give each one its own short part, so they can be told apart at a glance.
Keep it under 170 words of text. The engineer signs it, so don't overstate.
When it is published, answer with one short sentence."""

# The comparison run: same data, same tools for looking, but nobody has drawn or checked a map.
INVESTIGATE_NO_MAP = (
    INVESTIGATE.replace("An engineer has reviewed the map. Now solve the problem.", "Solve the problem of this case.")
    .replace("Only approved things and links count as known. Read the notes on anything that was rejected.", "Read the files that say what the signals mean.")
    + "\nThere is no map in this run, so ignore what the tools say about one."
)
