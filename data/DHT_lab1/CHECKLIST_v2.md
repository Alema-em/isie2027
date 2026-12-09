# DHT_heldout1 checklist v2 (local times)

- 14:00–14:06  dry_heat      zone 2    heat_for_overlap
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 14:01–14:06  heat_unplug   zone 2    overlap_with_heat_for_overlap
    → Unplug this zone (heat still on); keep others reporting
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 14:18–14:23  gateway_stop  AP/all    wifi_ap_off
    → Turn Wi-Fi AP OFF; leave server.py running; nodes stay up
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 14:35–14:40  node_unplug   zone 3    unplug_no_heat
    → Unplug this zone (no heat); keep others reporting
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 14:52–14:55  dry_heat      zone 1    heat_2
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 15:07–15:10  dry_heat      zone 2    heat_3
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)
- 15:22–15:25  dry_heat      zone 2    heat_1
    → Heat ON until T>=30, hold, then OFF
    → append events.csv: start then end (utc from schedule start_utc/end_utc)

Gateway stop = Wi-Fi AP off ~5 min; server.py stays up.
