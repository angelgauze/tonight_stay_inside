# Tonight, Stay Inside

A console-based game where you lock yourself in your apartment to survive a mysterious entity.

## Implementation rules

- Implement in **Python first**. Do not port to Java or C++ until explicitly approved.
- Once approved, Python, Java, and C++ must behave identically. Port changes exactly; do not add language-specific behavior.
- Keep gameplay data-driven where practical, and keep changes consistent with existing project structure and specs.

## Plot

The player is watching TV when an emergency broadcast reports an aggressive entity ravaging a secluded neighborhood. Looking out the window, the player sees the entity nearing their apartment building. They estimate they have limited time to barricade their apartment and survive the encounter.

This entity is the Bad Neighbor. There is one autonomous NPC in the game, and the same character is both the threat in the broadcast and the neighbor the player can encounter and try to recruit.

## Core gameplay

- The player secures their apartment by performing actions/items that improve an invisible **security rating**.
- The player needs a security rating of at least **3** to be able to win when time runs out.
- Actions cost time. When the timer expires, the ending sequence checks completed security tasks; if enough were completed, police arrive and eliminate the entity.
- Time is measured in **minutes**: the run starts with 90, an exploration action costs 3, and an encounter round costs 1. Informational commands and invalid or impossible actions cost nothing. The countdown is the only game-over trigger.

## Building map

```text
__________________________________________________________
|[ O ][ O ][ O ][ O ][ O ]|                         |                |     |
|                         |                         |     Your       |     |
|        Laundry          |                         |   Apartment    |     |
|                         |                         |                |     |
|___\_/____\_/__ __\   ___|_________________________|_______\  ______|     |
                                                                          |
___________\   _ Roof     _________________________\     ______________  |
|  Reception  |_______|                         |   Janitor's Room   |     |
|__]   ______ |_______|                         |                    |     |
|__]  /       |_______|                         |                    |     |
|__]          |_______|                         |                    |     |
|__]__________|_______|_________________________|____________________|     |
```

Use this as the conceptual layout; adapt labels/formatting only when needed for console rendering, but preserve locations and connectivity intent.

## Security tasks

Completing tasks raises the apartment's security. The player needs at least 3 completed tasks by the end.

1. **Block the door with the couch** - Simple, but prevents exiting the apartment afterward. Best saved for last.
2. **Barricade the window** - Obtain metal panels from the Laundry and screw them onto the apartment window.
3. **Break the fire escape** - Unscrew the ladder on the roof that leads to the apartment.
4. **Build a weapon** - Combine a mop, kitchen knife, and duct tape to create a spear.
5. **Recruit the neighbor** - Win an engagement with the bad neighbor, then talk them down five times with the `talk` command. A recruited neighbor moves into the apartment and stays there for the rest of the run.

Phase 6 implements all five tasks, including spear crafting and recruitment.
Recruitment uses a separate dialogue DFA (`data/dialogue.fsm`); the Neighbor
controller DFA is unchanged, and the reachable maximum security rating is 5.

## Bad Neighbor NPC

The bad neighbor is an autonomous NPC modeled with a finite state machine. The automaton owns high-level behavior only: room position, inventory, engagement, and recruitment are game-engine state, and reach the automaton only as emitted events. Do not add states or events for engagement or recruitment. The recruitment conversation is a separate dialogue DFA in `data/dialogue.fsm`.

- The neighbor moves randomly from room to room.
- On the map, represent the neighbor as `0^0` when visible.
- The neighbor acts/moves as time passes and when the player performs time-costing actions.
- If the player enters a room occupied by the bad neighbor, present two options:
  - **flee** - Choose a different room to go to.
  - **engage** - Roll 1d20. The player needs at least **10** to win the engagement and force the neighbor out of the room.
- Engagement roll can be modified by items (for example, mop or spear): `roll + highest item bonus = final result`.
- Losing an engagement costs time and prevents the player from completing their intended room action.
- The entity is narrative only. It has no controller and never breaks in; the Neighbor only roams the common rooms. The countdown ends the run, not the Neighbor.

## Player commands

The player interacts through typed prompt commands:

| Command | Syntax | Time |
|---|---|---|
| `help` | `help` | no |
| `look` | `look` | no |
| `take` | `take <item>` | 3 min |
| `go` | `go <room>` | 3 min |
| `inventory` | `inventory` | no |
| `use` | `use <item> on <target>` | 3 min |
| `craft` | `craft <craftable>` | 3 min |
| `status` | `status` | no |
| `wait` | `wait` | 3 min |
| `talk` | `talk <approach>` | 1 min (subdued encounter only) |
| `engage` | `engage` | 1 min (encounter only) |
| `flee` | `flee <room>` | 2–3 min (encounter only) |
| `quit` | `quit` | no |

Command parsing and output should be consistent and testable. The authoritative grammar, slot vocabularies, and error messages are in `docs/spec/commands.md`; the turn pipeline and event mapping are in `docs/spec/turn-order.md`. As new commands/actions are added, document their syntax and effects in specs.
