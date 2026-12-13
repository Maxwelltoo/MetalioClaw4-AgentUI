# Metalio Claw 4 expansion header

Transcribed from the supplied Cloud Zao product illustration. View the connector edge with the display facing up as shown in the illustration. The left block is marked UP and the right block DOWN. Each row is listed from left to right in that view. The mating board may mirror the connector.

| Block | Row | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| UP | Upper | GP48 | GP46 | GP23 | GP20 | GP18 |
| UP | Lower | GP47 | GP35 | GP21 | GP19 | GP17 |
| DOWN | Upper | GP16 | GP14 | DP | VOUT | GND |
| DOWN | Lower | GP15 | GP5 | DN | VBUS | GND |

The column numbers describe the illustration, not electrical pin numbering. These labels do not establish availability. The current board configuration already uses GPIO35 as BOOT_BUTTON_GPIO. Confirm orientation, multiplexing, voltage and current limits against the schematic before connecting hardware. No GPIO is claimed or enabled by this document.
