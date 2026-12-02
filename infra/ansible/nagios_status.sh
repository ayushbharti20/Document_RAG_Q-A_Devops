#!/usr/bin/env bash
# Runs on the monitoring server. Prints the Nagios state of the rag-app host and services.
# Usage: nagios_status.sh [force [seconds_to_wait]]  ("force" asks Nagios to re-check everything now)
S=/var/lib/nagios4/status.dat
if [ "${1:-}" = "force" ]; then
  now=$(date +%s)
  printf "[%s] SCHEDULE_FORCED_HOST_SVC_CHECKS;rag-app;%s\n" "$now" "$now" > /var/lib/nagios4/rw/nagios.cmd
  sleep "${2:-25}"
fi
echo "--- $(date '+%F %T') Nagios view of rag-app"
awk '/^hoststatus \{/{inb=1;h=""} inb&&/^[ \t]*host_name=/{sub(/^[ \t]*host_name=/,"");h=$0} inb&&/^[ \t]*current_state=/{sub(/^[ \t]*current_state=/,"");if(h=="rag-app")print "HOST rag-app:", (($0+0)==0?"UP":"DOWN")} inb&&/^[ \t]*}/{inb=0}' $S
awk '
/^servicestatus \{/ {inb=1; h=""; s=""; st=0; t=1; o=""; next}
inb && /^[ \t]*host_name=/ {sub(/^[ \t]*host_name=/,""); h=$0}
inb && /^[ \t]*service_description=/ {sub(/^[ \t]*service_description=/,""); s=$0}
inb && /^[ \t]*current_state=/ {sub(/^[ \t]*current_state=/,""); st=$0+0}
inb && /^[ \t]*state_type=/ {sub(/^[ \t]*state_type=/,""); t=$0+0}
inb && /^[ \t]*plugin_output=/ {sub(/^[ \t]*plugin_output=/,""); o=$0}
inb && /^[ \t]*}/ {if (h=="rag-app") printf "%-20s %-9s %-5s %s\n", s, (st==0?"OK":(st==1?"WARNING":(st==2?"CRITICAL":"UNKNOWN"))), (t==1?"HARD":"SOFT"), substr(o,1,95); inb=0}
' $S | sort
