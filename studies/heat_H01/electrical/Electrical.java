package r10;

import static r10.Bench.*;
import java.util.EnumSet;
import java.util.Locale;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/** H01. Independent simulated output stage. Files only, no hardware interfaces. */
public final class Electrical {
    private static final double R=7.2, EPS=1e-8;
    private static final Pair COLD=new Pair(20,20), WARM=new Pair(32,32);
    private static final double[] BUS={10.8,12,13.2};
    private static final String[] MASK={"NONE","BACK","SEAT","BOTH"};
    enum Event {
        BOTH_COLD, BOTH_REGULATING, BOTH_ZERO, SEAT_ZERO, BACK_ZERO,
        TRUE_HOT_NO_NTC_RESPONSE, SENSOR_ONE_NAN, SENSOR_PAIR_DISAGREES,
        SENSOR_TRIP, SAMPLE_STALE, SENSOR_AT_36_9, BUS_READS_12,
        USER_STOP, LOCAL_STOP, SLEEP, Z01_BREAK, Z01_AUX_ONLY,
        Z01_BOTH_FALSILY_CLOSED, LIMIT_BACK, LIMIT_SEAT, LINK_LOSS,
        HALT_WATCHDOG, HALT_AND_LOCAL_STOP
    }
    // On an MCU stall retain the LAST PWM, not a new command from an absent tick.
    record Snapshot(Status status, boolean coil, int elapsedMs, double readV) {}
    private static void require(boolean condition, String name) {
        if (!condition) throw new AssertionError(name);
    }
    private static void near(double actual, double expected, String name) {
        require(Double.isFinite(actual) && Math.abs(actual-expected)<EPS, name+" "+actual+" != "+expected);
    }

    private static Snapshot exercise(Action mode, double volt, Event event) {
        Core c=new Core(7);
        Client client=new Client(7);
        var nc=EnumSet.allOf(Contact.class);
        Status s=null;
        for (int t=0;t<=2400;t+=100) {
            Action a=t==2200?mode:null;
            Sample v=new Sample(t,COLD,COLD,25.6,volt,true);
            s=c.tick(t,v,nc,t>=100 && t<=2100,client.respond(s,t,a));
        }
        require(s.active() && s.simulatedK1() && s.mode().name().equals(mode.name()),"initial start");
        if (event==Event.HALT_WATCHDOG || event==Event.HALT_AND_LOCAL_STOP) {
            require(c.gate.closed(2750,nc),"watchdog boundary");
            int elapsed=351;
            if (event==Event.HALT_AND_LOCAL_STOP) {
                nc.remove(Contact.LOCAL_STOP);
                elapsed=1;
            }
            boolean gate=c.gate.closed(2400+elapsed,nc);
            require(!gate,"independent cutout");
            return new Snapshot(s,gate,elapsed,volt);
        }
        Pair b=COLD,l=COLD;
        Action action=null;
        long stamp=2500;
        boolean aux=true;
        double measured=volt;
        switch (event) {
          case BOTH_REGULATING -> {b=new Pair(28,29);l=new Pair(29,30);}
          case BOTH_ZERO -> {b=WARM;l=WARM;}
          case BACK_ZERO -> b=WARM;
          case SEAT_ZERO -> l=WARM;
          case TRUE_HOT_NO_NTC_RESPONSE -> l=new Pair(20,20); // Injected hidden state, not a calculated temperature.
          case SENSOR_ONE_NAN -> l=new Pair(20,Double.NaN);
          case SENSOR_PAIR_DISAGREES -> b=new Pair(20,29);
          case SENSOR_TRIP -> l=new Pair(33,37);
          case SENSOR_AT_36_9 -> {b=WARM;l=new Pair(36.8,36.9);}
          case SAMPLE_STALE -> stamp-=251;
          case USER_STOP -> action=Action.STOP;
          case LOCAL_STOP -> nc.remove(Contact.LOCAL_STOP);
          case SLEEP -> action=Action.SLEEP;
          case LIMIT_BACK -> nc.remove(Contact.LIMIT_BACK);
          case LIMIT_SEAT -> nc.remove(Contact.LIMIT_SEAT);
          case Z01_BREAK -> {nc.remove(Contact.Z01);aux=false;}
          case Z01_AUX_ONLY -> aux=false;
          case Z01_BOTH_FALSILY_CLOSED -> aux=true;
          case BUS_READS_12 -> measured=12;
          default -> {}
        }
        int elapsed=100;
        if (event==Event.LINK_LOSS) {
            while (s.active() && elapsed<=1500) {
                int now=2400+elapsed;
                s=c.tick(now,new Sample(now,b,l,25.6,measured,true),nc,false,null);
                if (!s.active()) break;
                elapsed+=100;
            }
            require(s.fault().equals("NO_RECEIPT") && elapsed==900,"link loss from last successful tick");
        } else {
            s=c.tick(2500,new Sample(stamp,b,l,25.6,measured,aux),nc,false,
                     client.respond(s,2500,action));
        }
        boolean enabled=switch(event) {
            case BOTH_COLD, BOTH_ZERO, BOTH_REGULATING, BACK_ZERO, SEAT_ZERO, SENSOR_AT_36_9,
                 TRUE_HOT_NO_NTC_RESPONSE, BUS_READS_12, Z01_BOTH_FALSILY_CLOSED -> true;
            default -> false;
        };
        require(s.simulatedK1()==enabled && s.requestK1()==enabled,"K1 "+event);
        if (!enabled) near(s.backW()+s.seatW(),0,"stopped");
        if (event==Event.BOTH_ZERO || event==Event.SENSOR_AT_36_9) near(s.backW()+s.seatW(),0,"regulation");
        if (event==Event.BOTH_REGULATING) near(s.backW()+s.seatW(),9,"proportional");
        return new Snapshot(s,s.simulatedK1(),elapsed,measured);
    }

    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        Path dest=Path.of(args[0]); Files.createDirectories(dest);
        near(EQUIVALENT_OHM,R,"R10 equivalent");
        List<String> rows=new ArrayList<>();
        rows.add("mode_at_start,event,bus_V,read_V,age_from_last_tick_ms,last_mode,last_fault,last_K1_command,coil_after_gate,K1_welded,K1_effective,shorted_switch,open_series_disconnect,last_back_W,last_seat_W,effective_duty_back,effective_duty_seat,load_back_W,load_seat_W,total_W");
        double peak=0;
        int trials=0, residual=0;
        for (double volt:BUS) for(Action mode:new Action[]{Action.WORK,Action.PREHEAT}) for(Event ev:Event.values()) {
            var snap=exercise(mode,volt,ev);
            var s=snap.status;
            double[] req={s.backW(),s.seatW()};
            double full=volt*volt/R;
            for (boolean weld:new boolean[]{false,true}) for(int shorted=0;shorted<4;shorted++)
            for(int cut=0;cut<4;cut++) {
                boolean k1=weld || snap.coil;
                double[] w=new double[2],d=new double[2];
                for(int i=0;i<2;i++) {
                    int mask=1<<i;
                    boolean failed=(shorted&mask)!=0, seriesOpen=(cut&mask)!=0;
                    d[i]=failed?1:Math.min(1,req[i]*R/(snap.readV*snap.readV));
                    w[i]=k1 && !seriesOpen ? full*d[i]:0;
                    require(w[i]>=0 && w[i]<=full+EPS,"passive upper bound");
                    if (!k1 || seriesOpen) near(w[i],0,"isolated");
                    if (!failed && k1 && !seriesOpen && ev!=Event.BUS_READS_12) near(w[i],req[i],"PWM");
                    if (k1 && failed && !seriesOpen) near(w[i],full,"shorted switch");
                }
                double total=w[0]+w[1];
                if (shorted==0 && cut==0 && !weld && ev!=Event.BUS_READS_12)
                    near(total,snap.coil?req[0]+req[1]:0,"tracking");
                if (!snap.coil && !weld) near(total,0,"healthy open K1");
                if (!snap.coil && weld && shorted==0 && !s.active()) near(total,0,"PWM still works");
                if (ev==Event.BOTH_ZERO && cut==0 && shorted==2) near(total,full,"silent channel failure");
                if (ev==Event.USER_STOP && weld && shorted==2 && cut==0) near(total,full,"weld plus switch fault");
                if (ev==Event.HALT_WATCHDOG && weld && shorted==0 && cut==0)
                    near(total,Math.min(40,2*full),"held PWM plus weld");
                if (ev==Event.BUS_READS_12 && cut==0 && shorted==0) near(total,2*full,"bus misread");
                if (total>EPS && req[0]+req[1]==0) residual++;
                peak=Math.max(peak,total);
                trials++;
                rows.add(String.format("%s,%s,%.1f,%.1f,%d,%s,%s,%b,%b,%b,%b,%s,%s,%.6f,%.6f,%.9f,%.9f,%.6f,%.6f,%.6f",
                    mode,ev,volt,snap.readV,snap.elapsedMs,s.mode(),s.fault(),s.requestK1(),snap.coil,weld,k1,
                    MASK[shorted],MASK[cut],req[0],req[1],d[0],d[1],w[0],w[1],total));
            }
        }
        near(peak,48.4,"peak");
        require(residual>0,"expected counterexamples");
        Files.write(dest.resolve("electrical.csv"),rows);
        String json=String.format("""
            {
              "bench": "R10 unmodified Java, two ideal 7.2 ohm loads, simulated only",
              "events": %d, "modes": 2, "cases": %d,
              "K1_states": 2, "switch_masks": 4, "series_disconnect_masks": 4,
              "cases_nonzero_despite_both_requests_zero": %d,
              "full_conduction_by_bus": [
                {"V":10.8,"A_each":%.6f,"W_each":%.6f,"W_both":%.6f},
                {"V":12.0,"A_each":%.6f,"W_each":%.6f,"W_both":%.6f},
                {"V":13.2,"A_each":%.6f,"W_each":%.6f,"W_both":%.6f}
              ],
              "peak_W_in_matrix": %.6f,
              "invariants_passed": true, "residual_power_possible": true,
              "hardware_validated": false,
              "scope": "Snapshots, not rates or thermal transients. A series disconnect is an assumed condition, not evidence of a trip."
            }
            """,Event.values().length,trials,residual,10.8/R,10.8*10.8/R,2*10.8*10.8/R,12/R,144/R,288/R,
                13.2/R,13.2*13.2/R,2*13.2*13.2/R,peak);
        Files.writeString(dest.resolve("electrical.json"),json);
        System.out.print(json);
    }
}
