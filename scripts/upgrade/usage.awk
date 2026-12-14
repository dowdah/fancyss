$1>=since && (!until || $1<=until) && NF>=7 {
    if (!n) first=$1
    if (!n || $2<low) low=$2
    if(n && $1-last>gap) gap=$1-last
    last=$1
    n++
    for(i=4;i<=NF;i++) {
        split($i,c,":")
        k=c[1] ":" c[2] ":" c[3]
        seen[k]++
        if(c[5]+0>high[k]) high[k]=c[5]+0
        if(c[6]+0>threads[k]) threads[k]=c[6]+0
        if(c[7]+0>fd[k]) fd[k]=c[7]+0
        if(c[8]+0>conns[k]) conns[k]=c[8]+0
        rss[k]=c[5]
    }
}
END {
    print "samples",n,"first",first,"last",last,"elapsed",last-first,"maxgap",gap,"low_kib",low
    for(k in seen) print k,"n",seen[k],"peak_kib",high[k],"last_kib",rss[k],"max_threads",threads[k],"max_fd",fd[k],"max_conn",conns[k]
}
