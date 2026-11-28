# Tonight, Stay Inside

A console based game where you lock yourself in your apartment to survive a mysterious entity.

The game should be implemented in Python first before completed before porting to the other languages: Java and C++. Don't code in languages other than Python, unless told so or given the ok. The game should be ported exactly the same for each language

For the gameplay, the player needs to secure themselves in their own apartment by using items to perform actions that make it more secure: each action improves an invisible "security rating". You win the game when the player reaches the minimum required security rating.

These actions can range from locking the door to having a loaded gun in their inventory.

## Available Player Commands

Player types these in prompt to do interact with the environment and

- help
- look
- take
- go to
- inventory
- use

## Neighbor NPC

The neighbor is where the finite state-machine comes in
The neighbor goes to a random part of the apartment/map
