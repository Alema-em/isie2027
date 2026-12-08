# HTTP receiver

Nodes POST `http://<pi>:8080/api/telemetry` and poll `http://<pi>:8080/api/cmd?zone=N`. `GATEWAY_HOST` in the node sketch must be the Pi address. Reflash a board after that address changes.

```
sudo apt-get update && sudo apt-get install -y python3-flask
python3 dashboard/server.py --session SESSION_NAME
```

Health checking is on unless you pass `--no-health`. The page is `http://<pi>:8080`.
