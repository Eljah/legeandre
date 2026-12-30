package h02;

import java.util.Set;

/**
 * Requirements simulator only. No GPIO, remote commands, reset of a fault or mode for people.
 * One instance represents one keyed bench trial. Independent trips are sampled abstractions.
 */
final class Guard {
    static final int CYCLE_MS=300_000, WATCH_MS=250, RESPONSE_MS=90_000, COOL_MS=300_000;
    static final double START_C=28, GOAL_C=31, LIMIT_C=32, RESPONSE_K=0.3;
    enum Permit { DUMMY_RIG, KEY, STOP_RELEASED, Z01_MAIN, Z01_AUX, DRY, FLAT, LINK, CHALLENGE,
                  LIMIT_BACK, LIMIT_SEAT, HARD_TIMER, SERVICE_CLEAR, SUPPLY_HEALTHY, LOOM_ID, CONNECTORS_COOL }
    enum Mode { LOCKED, READY, RUN, COOL, ENDED, FAULT }
    record Pair(double a,double b) {
        double max(){return Math.max(a,b);}
        boolean plausible(){return Math.min(a,b)>=0 && max()<=60 && Math.abs(a-b)<=5;}
        boolean responded(Pair base){return Math.min(a-base.a,b-base.b)>=RESPONSE_K;}
    }
    // guardMax is the highest reading across separate local limit channels, never the true peak.
    record Reading(Pair back,Pair seat,double guardMax,long time) {
        boolean cold(){return Math.max(guardMax,Math.max(back.max(),seat.max()))<=START_C;}
    }
    record Input(long time,Reading r,double volts,Set<Permit> closed,Power.Feedback fb,
                 boolean service, boolean start, boolean stop,int zones, double rB, double rS) {}
    private final double trip;
    Guard(){this(LIMIT_C);}
    Guard(double trip){
        if(trip!=LIMIT_C && trip!=34)throw new IllegalArgumentException("trial threshold");
        this.trip=trip;
    }
    private long last=-1,changed=-1,started,coolSince;
    private Mode mode=Mode.LOCKED;
    private boolean release,previousService=true;
    private String reason="LOCKED";
    private Reading baseline;
    private int mask;
    Mode mode(){return mode;}
    int mask(){return mask;}
    String reason(){return reason;}
    private void change(long t,int desired){
        if(mask!=desired){mask=desired;changed=t;}
    }
    private int fault(long t,String why){
        if(mode!=Mode.FAULT){mode=Mode.FAULT;reason=why;}
        change(t,0);return 0;
    }
    private void stop(long t,String why){
        mode=Mode.COOL;reason=why;coolSince=t;change(t,0);
    }
    // External watchdog is evaluated even if no further tick arrives.
    boolean energized(long t){
        return mode==Mode.RUN && mask!=0 && t>=last && t-last<WATCH_MS && t-started<CYCLE_MS;
    }
    private static boolean identity(double r, double nominal){
        // ±0.25 ohm assumed measurement uncertainty, including the harness, inside ±5%.
        return r-0.25>=nominal*.95 && r+0.25<=nominal*1.05;
    }
    int tick(Input in) {
        if(mode==Mode.FAULT)return 0;
        if(in==null)return fault(last,"NO_INPUT");
        long t=in.time;
        if(t<0 || t<=last || (last>=0 && t-last>=WATCH_MS))return fault(t,"CLOCK_OR_WD");
        last=t;
        for(Permit p:Permit.values())if(in.closed==null||!in.closed.contains(p))return fault(t,p.name());
        if(!(in.volts>=10.8 && in.volts<=13.2))return fault(t,"BUS");
        if(!identity(in.rB,Power.BACK_OHM)||!identity(in.rS,Power.SEAT_OHM))return fault(t,"COLD_ID");
        Reading a=in.r;
        if(a==null||a.time<0||a.time>t||t-a.time>150)return fault(t,"SAMPLE");
        if(a.back==null||a.seat==null||!a.back.plausible()||!a.seat.plausible())return fault(t,"NTC");
        if(!(a.guardMax>=0 && a.guardMax<trip))return fault(t,"ARRAY");
        if(Math.max(a.back.max(),a.seat.max())>=trip)return fault(t,"HIGH");
        if(in.fb==null)return fault(t,"NO_FEEDBACK");
        if(changed<0 || t-changed>=Power.SETTLE_MS){
            String err=Power.check(mask,mask!=0,in.volts,in.fb);
            if(!err.isEmpty())return fault(t,"FEEDBACK_"+err);
        }
        boolean serviceEdge=in.service&&!previousService;
        previousService=in.service;
        if(in.stop){if(mode==Mode.RUN||mode==Mode.READY)stop(t,"STOP");return 0;}
        if(mode==Mode.LOCKED){
            if(serviceEdge && !in.start && a.cold()){
                mode=Mode.READY;reason="READY";release=true;started=t;
            }
        }else if(mode==Mode.READY){
            if(t-started>=30_000 || !a.cold())return fault(t,"START_WINDOW");
            if(in.start && release && !in.service){
                if(in.zones<1||in.zones>3)return fault(t,"MASK");
                started=t;mode=Mode.RUN;reason="RUN";baseline=a;change(t,in.zones);
            }
            release=!in.start;
        }else if(mode==Mode.RUN){
            if(t-started>=CYCLE_MS)stop(t,"TIME");
            else {
                int next=mask;
                if(a.back.max()>=GOAL_C)next&=~1;
                if(a.seat.max()>=GOAL_C)next&=~2;
                if(t-started>=RESPONSE_MS){
                    if((next&1)!=0 && !a.back.responded(baseline.back))return fault(t,"NO_RISE_B");
                    if((next&2)!=0 && !a.seat.responded(baseline.seat))return fault(t,"NO_RISE_S");
                }
                change(t,next);
                if(mask==0)stop(t,"TARGET");
            }
        }else if(mode==Mode.COOL && t-coolSince>=COOL_MS && a.cold())mode=Mode.ENDED;
        return mask;
    }
}
