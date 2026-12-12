$1>=since && $2>0 {
    if (!n || $2<low) low=$2
    last=$1
    n++
    for(i=3;i<=NF;i++) {
        split($i,c,":")
        k=c[1] ":" c[2]
        seen[k]++
        if(c[3]+0>high[k]) high[k]=c[3]+0
        if(c[4]+0>fd[k]) fd[k]=c[4]+0
        rss[k]=c[3]
    }
}
END {
    print "samples",n,"last",last,"low_kib",low
    for(k in seen) print k,"observed",seen[k],"peak_kib",high[k],"last_kib",rss[k],"max_fd",fd[k]
}
