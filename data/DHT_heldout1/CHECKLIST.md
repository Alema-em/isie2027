# DHT_heldout1 checklist (local times)

- 19:20–19:23  dry_heat      zone 1    heat_9
- 19:36–19:39  dry_heat      zone 1    heat_2
- 19:52–19:55  dry_heat      zone 3    heat_10
- 20:08–20:11  dry_heat      zone 2    heat_4
- 20:24–20:27  dry_heat      zone 1    heat_6
- 20:40–20:46  dry_heat      zone 1    heat_for_overlap
- 20:41–20:46  heat_unplug   zone 1    overlap_with_heat_for_overlap
- 20:58–21:03  node_unplug   zone 3    unplug_no_heat
- 21:15–21:18  dry_heat      zone 2    heat_7
- 21:31–21:36  gateway_stop  AP/all    wifi_ap_off
- 21:48–21:51  dry_heat      zone 1    heat_5
- 22:04–22:07  dry_heat      zone 2    heat_3
- 22:20–22:23  dry_heat      zone 1    heat_8
- 22:36–22:39  dry_heat      zone 3    heat_1

Rules: execute in this order only; append start/end rows to events.csv as you go.
Gateway stop = Wi-Fi AP off ~5 min with server.py still running; nodes stay up.
