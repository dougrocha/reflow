#!/bin/sh
echo "$(date +%s.%N) ppid=$PPID $2" >> /tmp/builds-r4/prod/python3.log
exec /usr/bin/python3 "$@"
