        # Trusted DNS uses the proxy domain set, but these payloads use direct transport.
        | if (.routing.rules? | type) == "array" then
            .routing.rules |= (
                def body: .ruleTag=="fss_cm_recording_body_domain" and .outboundTag=="direct";
                def proxy: .ruleTag=="fss_internal_proxy_site";
                if (map(select(body))|length)==1 and (map(select(proxy))|length)==1 then
                    map(select(body))[0] as $b
                    | [ .[] | if body then empty elif proxy then $b,. else . end ]
                else . end
            )
          else . end
