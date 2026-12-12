		# Only this explicit DIRECT preset needs the same trusted DNS as Graph.
		if (target == "" || target == "REJECT" ||
		    (target == "DIRECT" && $5 != "custom_cm_recording_body")) next
