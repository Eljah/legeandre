package h02;

/**
 * Separate, non-retriggerable output disconnect D0 upstream of K0.
 * Manual inspection before a new test is external. Run and trip represent hardwired paths.
 * DELAY_MS bounds are scenario assumptions, not measured release times.
 */
final class Source {
    static final long DELAY_MS=100;
    private final long duration;
    Source(){this(false);}
    Source(boolean diagnostic){duration=diagnostic?10_000:Guard.CYCLE_MS;}
    private long start=-1, isolate=-1, last=-1;
    private boolean residual;
    boolean tick(long now,boolean running,boolean trip,Power.Feedback fb){
        if(now<0 || now<=last){isolate=0;residual=true;return false;}
        last=now;
        if(start<0 && running && !trip && isolate<0)start=now;
        if(isolate<0 && (trip || start>=0 && (!running || now-start>=duration)))
            isolate=now;
        if(isolate>=0 && now-isolate>=2*DELAY_MS &&
           !Power.check(0,false,12,fb).isEmpty())residual=true;
        return start>=0 && (isolate<0 || now-isolate<DELAY_MS);
    }
    boolean residualAlarm(){return residual;}
}
