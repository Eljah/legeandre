package h02;

import static h02.Guard.*;
import static h02.Power.*;
import java.nio.file.*;
import java.util.*;

/** Executes assertions as part of Maven verify, even when -ea is not set. */
public final class Run {
    private static final List<String> proof=new ArrayList<>(List.of("test,result"));
    private static void test(String what,boolean ok){
        if(!ok)throw new AssertionError(what);
        proof.add(what+",PASS");
    }
    static final class Rig {
        Guard g=new Guard();
        long t=-100,age=0;
        double bus=12,rb=56,rs=68,lim=20;
        EnumSet<Permit> contacts=EnumSet.allOf(Permit.class);
        Pair back=new Pair(20,20),seat=back;
        boolean start,service,stop;
        int zones=3,stuck;
        Feedback feedback=evaluate(0,false,12,56,68,0,0).feedback();
        int step(){
            t+=100;
            int d=g.tick(new Input(t,new Reading(back,seat,lim,t-age),bus,contacts,feedback,service,start,stop,zones,rb,rs));
            feedback=evaluate(d,g.energized(t),bus,56,68,stuck,0).feedback();
            return d;
        }
        Rig run(){
            step();service=true;step();service=false;start=true;
            if(step()!=zones)throw new AssertionError("unexpected startup denial "+g.reason());
            start=false;return this;
        }
        boolean fault(){return step()==0 && g.mode()==Mode.FAULT;}
    }
    static void supervisor(Path out)throws Exception{
        for(Permit p:Permit.values()){
            Rig r=new Rig().run();
            r.contacts.remove(p);
            test("direct_"+p,r.fault()&&r.g.reason().equals(p.name()));
            r.contacts.add(p);r.service=true;r.step();r.start=true;
            test("latched_"+p,r.fault());
        }
        Rig r=new Rig();
        r.start=true;r.service=true;
        for(int i=0;i<20;i++)r.step();
        test("boot_held", r.g.mode()==Mode.LOCKED);
        r=new Rig();r.rb=7.2;test("reject_legacy",r.fault());
        r=new Rig();r.rs=56;test("mismatched_identity",r.fault());
        r=new Rig();r.rb=53.4;test("cold_id_uncertainty",r.fault());
        r=new Rig();r.contacts.remove(Permit.SERVICE_CLEAR);test("power_cycle_no_clear",r.fault());
        r=new Rig();r.lim=29;r.step();r.service=true;r.step();test("warm_start_denied",r.g.mode()==Mode.LOCKED);
        r=new Rig().run();r.age=151;test("stale",r.fault());
        r=new Rig().run();r.age=-1;test("future",r.fault());
        r=new Rig().run();r.bus=13.21;test("overvoltage",r.fault());
        r=new Rig().run();r.bus=10.79;test("undervoltage",r.fault());
        r=new Rig().run();r.seat=new Pair(22,Double.NaN);test("sensor_invalid",r.fault());
        r=new Rig().run();r.seat=new Pair(20,25.1);test("sensor_split",r.fault());
        r=new Rig().run();r.lim=32;test("distributed_limit",r.fault());
        r=new Rig().run();r.lim=Double.NaN;test("array_invalid",r.fault());
        r=new Rig().run();r.t-=100;test("replay",r.fault());
        r=new Rig().run();test("stall_no_further_tick",r.g.energized(r.t+249)&&!r.g.energized(r.t+250));
        r.t+=150;test("watchdog_latch",r.fault());
        r=new Rig().run();r.stop=true;r.start=true;
        test("stop_priority",r.step()==0&&r.g.mode()==Mode.COOL);
        r.feedback=new Feedback(0,0,.006,0);test("residual_during_held_stop",r.fault());
        r=new Rig().run();r.back=new Pair(31,30);test("back_only_off",r.step()==2);
        r.back=new Pair(25,25);test("no_branch_reheat",r.step()==2);
        r.seat=new Pair(31,31);test("both_off",r.step()==0&&r.g.mode()==Mode.COOL);
        r.seat=new Pair(29,29);for(int i=0;i<3100;i++)r.step();
        test("warm_cooldown",r.g.mode()==Mode.COOL);
        r.seat=new Pair(20,20);r.start=true;r.service=true;
        test("ended_no_restart",r.step()==0&&r.g.mode()==Mode.ENDED&&r.step()==0);
        r=new Rig().run();
        for(int i=1;i<900;i++)r.step();
        test("two_stale_values_fresh_time",r.fault()&&r.g.reason().equals("NO_RISE_B")&&r.t==90200);
        r=new Rig().run();r.back=new Pair(20,22);r.seat=new Pair(21,21);
        for(int i=1;i<900;i++)r.step();
        test("single_frozen",r.fault()&&r.g.reason().equals("NO_RISE_B"));
        r=new Rig().run();r.back=new Pair(21,21);r.seat=r.back;r.start=true;
        for(int i=1;i<3000;i++)r.step();
        test("non_retriggerable",r.g.mode()==Mode.RUN&&r.step()==0&&r.g.reason().equals("TIME"));
        r=new Rig().run();r.stuck=KB|QB;r.back=new Pair(31,31);
        test("mixed_double_before_check",r.step()==2&&r.feedback.backA()>0);
        test("mixed_double_after_check",r.fault()&&r.feedback.backA()==0&&r.feedback.seatA()==0);
        r=new Rig().run();r.stuck=K0|QB;r.stop=true;
        test("old_double_stops",r.step()==0&&r.feedback.backA()==0&&r.feedback.afterK0V()==12);
        test("weld_inhibits",r.fault());
        var source=new Source();
        var zero=new Feedback(0,0,0,0);
        var welded=evaluate(0,false,12,56,68,K0|KB|QB,0).feedback();
        test("D0_boot",!source.tick(0,false,false,zero));
        test("D0_run",source.tick(100,true,false,zero));
        test("D0_release_delay",source.tick(200,false,true,welded));
        test("D0_independent_break",!source.tick(300,false,true,welded));
        test("D0_failure_alarm",!source.tick(400,true,false,welded)&&source.residualAlarm());
        test("D0_no_restart",!source.tick(500,true,false,zero));
        source=new Source();source.tick(0,true,false,zero);
        test("D0_timer",source.tick(CYCLE_MS,true,false,zero)&&!source.tick(CYCLE_MS+100,true,false,zero));
        source=new Source(true);source.tick(0,true,false,zero);
        test("D0_pilot",source.tick(10000,true,false,zero)&&!source.tick(10100,true,false,zero));
        Files.createDirectories(out);
        Files.write(out.resolve("controller.csv"),proof);
        System.out.println((proof.size()-1)+" controller assertions");
    }
    public static void main(String[] args)throws Exception{
        Path out=Path.of(args[0]);
        supervisor(out);
        Power.main(new String[]{out.resolve("power").toString()});
        if(args.length==1)Field.main(args);
    }
}
