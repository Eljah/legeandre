package h02;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import java.util.StringJoiner;

/**
 * Unpowered H02 design exercise. No hardware interfaces.
 * Models settled ideal series paths, not switching transients or component ratings.
 * Demand and TF masks: BACK=1, SEAT=2. Failure bits mean forced closed.
 */
public final class Power {
    private Power() {}
    public static final int BACK=1, SEAT=2, K0=1, KB=2, KS=4, QB=8, QS=16;
    public static final double BACK_OHM=56, SEAT_OHM=68;
    public static final double OFF_A=.005, V_TOL=.5;
    public static final int SETTLE_MS=100;
    private static final double EPS=1e-10;

    /** Contacts are reconstructed NO states from independent guided feedback, not commands. */
    public record Feedback(int contacts, double afterK0V, double backA, double seatA) {}
    public record Stage(int contacts, double afterK0V, double backA, double seatA,
                        double backW, double seatW) {
        public Feedback feedback() {return new Feedback(contacts, afterK0V, backA, seatA);}
        public double totalW() {return backW+seatW;}
    }
    private static int request(int demand, boolean permit) {
        return !permit || demand==0 ? 0 : K0 | (demand<<1) | (demand<<3);
    }

    /** Direct hardware inhibit is assumed to remove relay drives and turn both Q off. */
    public static Stage evaluate(int demand, boolean permit, double bus, double rBack,
                                 double rSeat, int stuck, int openTF) {
        if ((demand&~3)!=0 || (openTF&~3)!=0 || (stuck&~31)!=0 ||
            !Double.isFinite(bus) || bus<0 || !(rBack>0) || !(rSeat>0) ||
            !Double.isFinite(rBack) || !Double.isFinite(rSeat))
            throw new IllegalArgumentException("invalid physical inputs");
        int closed=request(demand,permit)|stuck;
        double v=(closed&K0)!=0 ? bus : 0;
        double ib=(closed&(KB|QB))==(KB|QB) && (openTF&BACK)==0 ? v/rBack : 0;
        double is=(closed&(KS|QS))==(KS|QS) && (openTF&SEAT)==0 ? v/rSeat : 0;
        return new Stage(closed&7,v,ib,is,v*ib,v*is);
    }
    private static boolean currentOK(boolean on, double measured, double full) {
        return on ? measured>=.9*full && measured<=1.1*full : Math.abs(measured)<=OFF_A;
    }
    /** Empty string = steady-state readbacks agree. Caller owns transition timing and lockout. */
    public static String check(int demand, boolean permit, double bus, Feedback f) {
        if ((demand&~3)!=0) return "BAD_DEMAND";
        if (!(bus>=10.8 && bus<=13.2)) return "SUPPLY";
        if (f==null || !Double.isFinite(f.afterK0V) || !Double.isFinite(f.backA) ||
            !Double.isFinite(f.seatA) || (f.contacts&~7)!=0) return "FEEDBACK";
        int target=request(demand,permit)&7;
        if (Math.abs(f.afterK0V-(target!=0?bus:0))>V_TOL) return "K0_VOLTAGE";
        if (target!=f.contacts) return "CONTACTS";
        if (!currentOK((target&KB)!=0,f.backA,bus/BACK_OHM)) return "BACK_CURRENT";
        if (!currentOK((target&KS)!=0,f.seatA,bus/SEAT_OHM)) return "SEAT_CURRENT";
        return "";
    }

    private static void require(boolean test,String message) {
        if (!test) throw new AssertionError(message);
    }
    private static void near(double x,double y) {
        require(Math.abs(x-y)<EPS, x+" != "+y);
    }
    private static String csv(Object... items) {
        StringJoiner j=new StringJoiner(",");
        for(Object x:items) j.add(x instanceof Double d ?
            Double.toString(Math.rint(d*1e9)/1e9):String.valueOf(x));
        return j.toString();
    }
    private static String names(int mask) {
        StringJoiner j=new StringJoiner("+","",""); j.setEmptyValue("NONE");
        String[] ids={"K0","KB","KS","QB","QS"};
        for(int i=0;i<ids.length;i++) if((mask&(1<<i))!=0) j.add(ids[i]);
        return j.toString();
    }
    private static double undesired(int allowed,Stage st) {
        return ((allowed&BACK)==0 ? st.backW:0) + ((allowed&SEAT)==0 ? st.seatW:0);
    }

    // Independent path oracle: a disabled branch needs a welded branch contact AND a
    // shorted Q, plus a welded K0 unless the other branch is demanding power.
    private static boolean path(int zone,int allowed,int stuck,int openTF) {
        if ((openTF&zone)!=0) return false;
        if ((allowed&zone)!=0) return true;
        int faults=(zone==BACK ? KB|QB : KS|QS) | (allowed==0?K0:0);
        return (stuck&faults)==faults;
    }
    private static void feedbackExamples(Path dest) throws IOException {
        StringBuilder cases=new StringBuilder("event,seen_demand,intended_zones,actual_back_A,actual_seat_A,read_contacts,read_V,read_back_A,read_seat_A,diagnosis,unexpected_W_after_response\n");
        record Case(String name, int allowed, int stuck, int tf, Feedback f, String expected, boolean hidden) {}
        double ib=12/BACK_OHM, is=12/SEAT_OHM;
        Feedback zero=new Feedback(0,0,0,0);
        Case[] examples={
            new Case("zero_back_reading_while_on",3,0,0,new Feedback(7,12,0,is),"BACK_CURRENT",false),
            new Case("zero_seat_reading_while_on",3,0,0,new Feedback(7,12,ib,0),"SEAT_CURRENT",false),
            new Case("k0_weld_current_zero",0,K0,0,new Feedback(K0,12,0,0),"K0_VOLTAGE",false),
            new Case("k0_weld_rail_blind",0,K0,0,new Feedback(K0,0,0,0),"CONTACTS",false),
            new Case("k0_weld_rail_and_aux_blind",0,K0,0,zero,"",false),
            new Case("q_short_latent_under_open_KB",2,QB,0,new Feedback(5,12,0,is),"",false),
            new Case("branch_weld_and_short",2,KB|QB,0,new Feedback(7,12,ib,is),"CONTACTS",false),
            new Case("branch_weld_and_short_I_blind",2,KB|QB,0,new Feedback(7,12,0,is),"CONTACTS",false),
            new Case("branch_weld_and_short_aux_blind",2,KB|QB,0,new Feedback(5,12,ib,is),"BACK_CURRENT",false),
            new Case("branch_weld_and_short_both_blind",2,KB|QB,0,new Feedback(5,12,0,is),"",true),
            new Case("three_forced_closed",0,K0|KB|QB,0,new Feedback(3,12,ib,0),"K0_VOLTAGE",true),
            new Case("three_closed_explicit_TF_open",0,K0|KB|QB,BACK,new Feedback(3,12,0,0),"K0_VOLTAGE",false),
            new Case("three_closed_all_blind",0,K0|KB|QB,0,zero,"",true),
            new Case("tf_open_missing_load",1,0,BACK,new Feedback(3,12,0,0),"BACK_CURRENT",false),
            new Case("stale_expected_current_after_TF_open",1,0,BACK,new Feedback(3,12,ib,0),"",false),
            new Case("false_permission_all_inputs_held",3,0,0,new Feedback(7,12,ib,is),"",true)
        };
        for(Case c:examples) {
            Stage actual=evaluate(c.allowed,true,12,BACK_OHM,SEAT_OHM,c.stuck,c.tf);
            String code=check(c.allowed,true,12,c.f);
            require(code.equals(c.expected),c.name);
            Stage fin=evaluate(c.allowed,code.isEmpty(),12,BACK_OHM,SEAT_OHM,c.stuck,c.tf);
            int intended=c.name.equals("false_permission_all_inputs_held")?0:c.allowed;
            double residual=undesired(intended,fin);
            require((residual>EPS)==c.hidden,c.name);
            if(c.name.equals("false_permission_all_inputs_held")) near(fin.totalW(),12*(ib+is));
            cases.append(csv(c.name,c.allowed,intended,actual.backA,actual.seatA,c.f.contacts,c.f.afterK0V,
                             c.f.backA,c.f.seatA,code.isEmpty()?"NONE":code,residual)).append('\n');
        }
        Files.writeString(dest.resolve("feedback.csv"),cases);
        require(check(3,false,12,new Feedback(0,.5,-.005,.005)).isEmpty(),"off limits inclusive");
        require(!check(0,true,12,new Feedback(0,0,0,.00501)).isEmpty(),"off load current");
        require(!check(0,true,12,new Feedback(0,.501,0,0)).isEmpty(),"off voltage");
        require(!check(0,true,12,new Feedback(0,0,Double.NaN,0)).isEmpty(),"NaN current");
        require(!check(0,true,12,new Feedback(0,Double.NaN,0,0)).isEmpty(),"NaN voltage");
        require(!check(0,true,Double.NaN,zero).isEmpty(),"NaN bus");
        require(!check(0,true,12,null).isEmpty(),"missing readback");
        require(!check(0,true,12,new Feedback(-1,0,0,0)).isEmpty(),"contact mask");
        require(!check(1,true,12,new Feedback(3,12,ib*1.101,0)).isEmpty(),"high on current");
        require(!check(1,true,12,new Feedback(3,12,ib*.899,0)).isEmpty(),"low on current");
        require(check(1,true,12,new Feedback(3,12,ib,0)).isEmpty(),"nominal current");
    }

    // One added in-line contact after cold identification. No temperature claim.
    private static void connector(Path dest) throws IOException {
        StringBuilder rows=new StringBuilder("zone,bus_V,element_ohm,added_contact_ohm,current_A,drop_V,element_W,contact_W,diagnosis\n");
        for(int zone:new int[]{BACK,SEAT}) for(double v:new double[]{10.8,12,13.2})
        for(double factor:new double[]{.95,1,1.05}) {
            double element=(zone==BACK ? BACK_OHM : SEAT_OHM)*factor;
            for(double extra:new double[]{0,.05,.2,.5,1,2,4,6,8,10,15,element}) {
                double total=element+extra;
                Stage stage=evaluate(zone,true,v,total,total,0,0);
                double i=stage.backA+stage.seatA;
                near(stage.totalW(),i*i*element+i*i*extra);
                String code=check(zone,true,v,stage.feedback());
                if (zone==BACK && factor==1 && extra==6 && v==13.2)
                    require(code.isEmpty() && i*i*extra>.27,"heater current cannot confirm connector safety");
                if (extra==element) require(!code.isEmpty(),"missing loss");
                rows.append(csv(zone==BACK?"back":"seat",v,element,extra,i,i*extra,i*i*element,i*i*extra,
                                code.isEmpty()?"NONE":code)).append('\n');
            }
        }
        Files.writeString(dest.resolve("connector.csv"),rows);
    }

    public static void main(String[] args) throws Exception {
        Path dest=Path.of(args[0]); Files.createDirectories(dest);
        feedbackExamples(dest);
        connector(dest);
        int count=0, stoppedLe2=0, mixed2=0, unexpectedBefore=0, unexpectedAfter=0, tripped=0;
        double peak=0, peakB=0, peakS=0, jointTwoMaxJ=0;
        try(BufferedWriter w=Files.newBufferedWriter(dest.resolve("power.csv"))) {
            w.write("permit,demand,bus_V,back_ohm,seat_ohm,forced_closed,count_forced,explicit_TF_open,aux_mask,after_K0_V,back_A,seat_A,back_W,seat_W,unexpected_W,diagnosis,after_response_back_W,after_response_seat_W,residual_unrequested_W\n");
            for(double v:new double[]{10.8,12,13.2})
            for(double fb:new double[]{.95,1,1.05}) for(double fs:new double[]{.95,1,1.05})
            for(int demand=0;demand<4;demand++) for(boolean permit:new boolean[]{false,true})
            for(int mask=0;mask<32;mask++) for(int tf=0;tf<4;tf++) {
                int allowed=permit?demand:0, n=Integer.bitCount(mask);
                double rb=BACK_OHM*fb, rs=SEAT_OHM*fs;
                Stage s=evaluate(demand,permit,v,rb,rs,mask,tf);
                near(s.backW,path(BACK,allowed,mask,tf)?v*v/rb:0);
                near(s.seatW,path(SEAT,allowed,mask,tf)?v*v/rs:0);
                if (allowed==0 && n<=2) {near(s.totalW(),0); stoppedLe2++;}
                String diag=check(demand,permit,v,s.feedback());
                if(!diag.isEmpty()) tripped++;
                if(mask==0 && tf==0) require(diag.isEmpty(),"false trip");
                Stage fin=evaluate(demand,permit && diag.isEmpty(),v,rb,rs,mask,tf);
                double pre=undesired(allowed,s), post=undesired(allowed,fin);
                if(pre>EPS) {
                    unexpectedBefore++;
                    require(!diag.isEmpty(),"unseen heater under ideal feedback");
                }
                if(post>EPS) unexpectedAfter++;
                if (n<=2) {
                    near(post,0);
                    if (pre>EPS) {
                        require(n==2 && (allowed==BACK || allowed==SEAT),"mixed double fault");
                        mixed2++; jointTwoMaxJ=Math.max(jointTwoMaxJ,pre*SETTLE_MS/1000.);
                    }
                }
                if (n<=1) near(pre,0);
                if (n>=3 && post>EPS) {
                    require((mask&(K0|KB|QB))==(K0|KB|QB) || (mask&(K0|KS|QS))==(K0|KS|QS),
                            "unmodelled forced path");
                }
                peakB=Math.max(peakB,s.backW);peakS=Math.max(peakS,s.seatW);
                peak=Math.max(peak,s.totalW()); count++;
                w.write(csv(permit,demand,v,rb,rs,names(mask),n,tf,s.contacts,s.afterK0V,
                            s.backA,s.seatA,s.backW,s.seatW,pre,diag.isEmpty()?"NONE":diag,
                            fin.backW,fin.seatW,post)+"\n");
            }
        }
        near(peak,13.2*13.2/.95*(1/BACK_OHM+1/SEAT_OHM));
        require(count==27648 && stoppedLe2==8640 && mixed2==108 && unexpectedAfter>0,
                "matrix coverage");
        String summary=String.format(Locale.ROOT,"""
            {
              "simulation_only": true, "hardware_validated": false,
              "rows": %d, "stopped_or_both_off_with_up_to_two_stuck": %d,
              "nonzero_in_above_subset": 0, "single_stuck_unrequested_rows": 0,
              "two_stuck_mixed_request_unrequested_before_response": %d,
              "up_to_two_stuck_unrequested_after_ideal_feedback_response": 0,
              "any_fault_rows_with_diagnostic": %d,
              "unrequested_before_response_all_masks": %d,
              "unrequested_after_response_all_masks": %d,
              "peak_back_W": %.9f, "peak_seat_W": %.9f, "peak_total_W": %.9f,
              "mixed_two_stuck_extra_J_for_100ms_only": %.9f,
              "scope": "Settled states, not rates. Ideal feedback and independent drives. 100 ms excludes physical release delays. No TF trip or fuse clearing time credited."
            }
            """,count,stoppedLe2,mixed2,tripped,unexpectedBefore,unexpectedAfter,peakB,peakS,peak,jointTwoMaxJ);
        Files.writeString(dest.resolve("power.json"),summary);
        System.out.print(summary);
    }
}
