# Loxone examples

Open **Luxtronik-demo.Loxone** as a separate offline project in Loxone Config 17. It contains synthetic formula inputs and no connected outputs. Start simulation and read the AQ output of **Permit only**. Stop simulation before changing a constant. The editor may add default objects and show warnings about constants and unused hardware. Do not load this demo into a Miniserver.

| Requested | Returned | Sensor °C | Error | Expected |
| --- | --- | --- | --- | --- |
| 42 | 42 | 54.1 | 0 | 1 |
| 42 | 41 | 54.1 | 0 | 0 |
| 42 | 42 | 53.9 | 0 | 0 |
| 42 | 42 | 61.0 | 0 | 0 |
| 42 | 42 | 54.1 | 1 | 0 |

## Virtual connections

Import **VI_Luxtronik.xml** as a virtual HTTP input template and **VO_Luxtronik.xml** as a virtual output template into an offline copy of your own project. Check the resulting commands against the [connection table](https://github.com/0x90v1/loxberry-luxtronik#connect-loxone) before connecting anything. Both templates use the reserved host `loxberry.invalid`. Replace this locally and set the authorization header for both On and Off. Keep the local copy private. A positive output value sends a real request once connected.

The demo only evaluates the start condition. For a real installation, also require a valid, fresh response, a current active request and an independent valid tank sensor. Latch one permit per matching sequence. Clear it at the target, on error, on manual cancellation and on timeout. Keep independent equipment safeguards in place. A permit is not evidence of heater current.

## Kurztest auf Deutsch

Öffne die Demo separat und starte die Offline-Simulation. AQ am Baustein **Permit only** zeigt bei gültigen Eingangswerten 1. Ändere jeweils einen Wert entsprechend der Tabelle und prüfe das Ergebnis. Das Projekt hat keinen verbundenen Schaltausgang und ist ausschliesslich für die Simulation bestimmt.

Die XML-Vorlagen enthalten Platzhalter. Prüfe nach dem Import Adresse, Methoden, Befehlserkennung und die beiden HTTP-Header lokal in einer Projektkopie. Hinweise zur Freigabe und zum Abschalten stehen in der [deutschen Anleitung](https://github.com/0x90v1/loxberry-luxtronik/blob/main/docs/DE.md).
