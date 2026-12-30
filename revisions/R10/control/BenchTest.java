package r10;

import java.util.EnumSet;
import java.nio.file.Files;
import java.nio.file.Path;
import static r10.Bench.*;

public final class BenchTest {
    private static int passed;
    static final Pair COLD = new Pair(20, 20);
    static void check(boolean valid, String test) {
        if (!valid) throw new AssertionError(test);
        ++passed;
        System.out.println("PASS "+test);
    }

    static final class Rig {
        final Core core = new Core(9001);
        final Client client = new Client(9001);
        final EnumSet<Contact> nc = EnumSet.allOf(Contact.class);
        Status status;
        Pair back = COLD, seat = COLD;
        double bus = 12, battery = 25.6;
        long ms = 0, age;
        boolean arm, reverseAux;
        Rig() { tick(null); }
        void tick(Command message) {
            status = core.tick(ms, new Sample(ms-age, back, seat, battery, bus, nc.contains(Contact.Z01) ^ reverseAux), nc, arm, message);
            ms += 100;
        }
        void cycle(Action action) { tick(client.respond(status, ms, action)); }
        void hold() {
            arm = false; cycle(null);
            arm = true;
            for(int i=0; i<=20; i++) cycle(null);
            arm = false;
        }
        void start(Action mode) {
            hold();
            cycle(mode);
            if(!status.simulatedK1()) throw new AssertionError("missing start");
        }
        boolean off() {
            return !status.simulatedK1() && !status.requestK1() &&
                   status.backW()==0 && status.seatW()==0;
        }
        boolean fault(String fault) {
            return off() && status.mode()==Mode.FAULT && fault.equals(status.fault());
        }
    }

    static Rig working() {
        Rig r = new Rig();
        r.start(Action.WORK);
        return r;
    }
    static void inputChecks() {
        for(Contact c : Contact.values()) {
            Rig r = working();
            r.nc.remove(c);
            check(!r.core.gate.closed(r.ms-90, r.nc), "independent_open_"+c);
            r.cycle(null);
            check(r.fault(c.name()) && (c != Contact.Z01 || !r.status.z01Closed()), "reported_open_"+c);
            r.nc.add(c);
            r.cycle(Action.WORK);
            check(r.fault(c.name()), "no_automatic_restart_"+c);
            r.hold();
            check(r.off() && r.status.mode()==Mode.ARMED, "local_reset_"+c);
        }
        Rig disagree = working();
        disagree.reverseAux = true;
        disagree.cycle(null);
        check(disagree.fault("Z01_DISAGREE"), "auxiliary_contact_disagrees");
        Rig trip = working();
        trip.nc.remove(Contact.Z01);
        trip.core.gate.closed(trip.ms-80, trip.nc);
        trip.nc.add(Contact.Z01);
        trip.cycle(null);
        check(trip.fault("Z01"), "short_open_latched_between_ticks");
        Rig stalled = working();
        stalled.ms += 300;
        check(!stalled.core.gate.closed(stalled.ms, stalled.nc), "independent_watchdog");
        stalled.cycle(null);
        check(stalled.fault("CLOCK_OR_STALL"), "stall_latched");
        for(int index=0; index<4; index++) {
            for(double v : new double[]{Double.NaN, Double.POSITIVE_INFINITY, -16, 81, 37, 29}) {
                Rig r = working();
                double[] t = {20,20,20,20};
                t[index] = v;
                r.back = new Pair(t[0],t[1]);
                r.seat = new Pair(t[2],t[3]);
                r.cycle(null);
                check(r.status.mode()==Mode.FAULT && r.off(), "sensor_"+index+"_"+v);
            }
        }
        Rig high = working();
        high.back = new Pair(32,39);
        high.cycle(null);
        check(high.fault("OVERTEMP_BACK") && high.status.sensors().back().b()==39 &&
                high.status.sensors().back().max()==39, "secondary_sensor_visible_and_trips");
        Rig both = working();
        both.seat = new Pair(27,31);
        both.cycle(null);
        check(both.status.backW()==20 && both.status.seatW()==0, "seat_uses_maximum");
        both.back = new Pair(34,28);
        both.seat = new Pair(19,22);
        both.cycle(null);
        check(both.status.backW()==0 && both.status.seatW()==20, "independent_back_and_seat");
        both.back = new Pair(25,25);
        both.seat = COLD;
        both.cycle(null);
        check(Math.abs(both.status.backW()-18)<1e-8 && both.status.seatW()==20, "proportional_requests");
        Rig vlow = working();
        vlow.bus=10.8;
        vlow.cycle(null);
        check(Math.abs(vlow.status.backW()-16.2)<1e-8, "equivalent_supply_derating");
        vlow.bus=13.2;
        vlow.cycle(null);
        check(vlow.status.backW()==20 && vlow.status.seatW()==20, "high_supply_power_limit");
        Rig stale = working();
        stale.age = 251;
        stale.cycle(null);
        check(stale.fault("STALE_SAMPLE"), "stale_sensor");
        Rig future = working();
        future.age = -1;
        future.cycle(null);
        check(future.fault("STALE_SAMPLE"), "future_sensor");
        for(double v : new double[]{Double.NaN,10.7,13.3}) {
            Rig r = working();
            r.bus=v; r.cycle(null);
            check(r.fault("SUPPLY"), "bus_"+v);
        }
        for(double v : new double[]{Double.NaN,20.9,29.6}) {
            Rig r = working();
            r.battery=v; r.cycle(null);
            check(r.fault("SUPPLY"), "battery_"+v);
        }
    }

    static void linkChecks() {
        for(String loss : new String[]{"status", "ack", "repeat", "boot", "late"}) {
            Rig r = working();
            r.cycle(null);
            long start = r.status.id().issued();
            Status seen = r.status;
            for(int i=0; i<10; i++) {
                Command m = switch(loss) {
                    case "status" -> r.client.respond(null,r.ms,null);
                    case "ack" -> { r.client.respond(r.status,r.ms,null); yield null; }
                    case "repeat" -> new Command(Action.ACK,seen.id());
                    case "boot" -> new Command(Action.ACK,new Receipt(9000,r.status.id().seq(),r.status.id().issued()));
                    default -> r.client.respond(r.status,r.ms+LINK_MS,null);
                };
                r.tick(m);
                if(r.off()) break;
            }
            long elapsed = r.status.id().issued()-start;
            check(r.fault("NO_RECEIPT") && elapsed<=LINK_MS, "link_"+loss+"_ms_"+elapsed);
            r.cycle(Action.WORK);
            check(r.fault("NO_RECEIPT"), "reconnect_off_"+loss);
        }
        Rig r = working();
        Status frame = r.status;
        r.cycle(null);
        check(r.client.respond(frame,r.ms,null)==null, "duplicate_status_ignored");
        r.cycle(Action.STOP);
        check(r.off() && r.status.mode()==Mode.OFF, "local_client_stop");
        r.cycle(Action.WORK);
        check(r.off(), "stop_consumes_arm");
    }
    static void timing() {
        long min=Long.MAX_VALUE, max=0;
        for (int period=1; period<=MAX_STEP; period++) {
            Rig r = working();
            long confirmed = r.status.id().issued();
            r.cycle(null); // Last successful ACK for the status issued at 'confirmed'.
            while (!r.off() && r.ms-confirmed<3*LINK_MS) {
                r.ms = r.status.id().issued() + period;
                r.tick(null);
            }
            long dt=r.status.id().issued()-confirmed;
            if (!r.fault("NO_RECEIPT") || dt<LINK_MS || dt>=LINK_MS+period)
                throw new AssertionError("receipt deadline, period "+period);
            min=Math.min(dt,min);
            max=Math.max(dt,max);
        }
        check(min>=LINK_MS && max<LINK_MS+MAX_STEP, "link_loss_sweep_1_to_350_ms");
        System.out.println("TIMING "+min+" "+max);
    }

    static void stateChecks() {
        Rig cold = new Rig();
        cold.tick(new Command(Action.WORK,cold.status.id()));
        check(cold.off(), "boot_remote_only");
        cold.arm = true;
        for (int i=0;i<20;i++) cold.cycle(Action.WORK);
        check(cold.off() && cold.status.mode()==Mode.OFF, "short_arm");
        cold.hold();
        for(int i=0;i<600;i++) cold.cycle(null);
        cold.cycle(Action.WORK);
        check(cold.off() && cold.status.mode()==Mode.OFF, "expired_arm");
        Rig sleep = working();
        sleep.cycle(Action.SLEEP);
        sleep.cycle(Action.WORK);
        check(sleep.off() && sleep.status.mode()==Mode.SLEEP, "sleep_has_no_heat");
        for(Action a : new Action[]{Action.WORK,Action.PREHEAT}) {
            Rig r = new Rig();
            r.start(a);
            long end = r.status.id().issued() + (a==Action.WORK ? WORK_MS : PREHEAT_MS);
            while(r.ms<end) r.cycle(a);
            check(r.status.simulatedK1(), "maintained_link_"+a);
            r.cycle(a);
            check(r.off() && r.status.mode()==Mode.OFF, "hard_deadline_"+a);
        }
    }

    static void additionalChecks() {
        Rig missing = working();
        missing.status = missing.core.tick(missing.ms,null,missing.nc,false,null);
        check(missing.fault("NO_SAMPLE"), "no_sensor_packet");
        Rig absent = working();
        absent.status = absent.core.tick(absent.ms,
            new Sample(absent.ms,COLD,COLD,25.6,12,true),null,false,null);
        check(absent.off() && absent.status.mode()==Mode.FAULT, "missing_contact_bank");
        Rig rewind = working();
        rewind.ms -= 100;
        rewind.cycle(null);
        check(rewind.fault("CLOCK_OR_STALL"), "nonadvancing_clock");
        Rig malformed = working();
        Status invalid = new Status(malformed.status.id(),Mode.WORK,"",null,true,true,true,20,20);
        check(malformed.client.respond(invalid,malformed.ms,null)==null, "no_ack_for_missing_measurements");
        Rig armed = new Rig();
        armed.hold();
        Receipt first = armed.status.id();
        armed.tick(null);
        armed.tick(new Command(Action.WORK,first));
        check(armed.off(), "start_requires_latest_armed_receipt");
        Rig stuck = working();
        stuck.arm=true;
        stuck.nc.remove(Contact.LOCAL_STOP);
        stuck.cycle(null);
        stuck.nc.add(Contact.LOCAL_STOP);
        for(int i=0;i<40;i++) stuck.cycle(Action.WORK);
        check(stuck.fault("LOCAL_STOP"), "held_arm_cannot_reset_stop");
        Rig lost = working();
        for(int i=0;i<120;i++) lost.tick(lost.client.respond(null,lost.ms,null));
        check(lost.fault("NO_RECEIPT"), "A01_one_way_loss_after_12s");
        Rig desk = working();
        desk.nc.remove(Contact.DEPLOYED);
        desk.tick(null);
        check(desk.fault("DEPLOYED"), "desk_unlock_even_without_client");
        desk.nc.remove(Contact.Z01);
        desk.tick(null);
        check(desk.off() && !desk.status.z01Closed(), "open_after_desk_unlock");
    }

    // Re-enter modeled temperatures through both Java sensor pairs and the
    // same client/controller exchange. This checks numerical agreement only.
    static void checkClimate(Path csv) throws Exception {
        var data = Files.readAllLines(csv);
        var keys = java.util.List.of(data.get(0).split(","));
        int count=0;
        double maxError=0;
        Rig r = working();
        for(String row : data.subList(1,data.size())) {
            var fields=row.split(",");
            double back=Double.parseDouble(fields[keys.indexOf("back_peak_C")]);
            double seat=Double.parseDouble(fields[keys.indexOf("seat_peak_C")]);
            r.back=new Pair(back,back);
            r.seat=new Pair(seat,seat);
            r.cycle(null);
            if (!r.status.simulatedK1()) throw new AssertionError("invalid thermal case "+count);
            maxError=Math.max(maxError,Math.abs(r.status.backW()-Double.parseDouble(fields[keys.indexOf("back_W")])));
            maxError=Math.max(maxError,Math.abs(r.status.seatW()-Double.parseDouble(fields[keys.indexOf("seat_W")])));
            count++;
        }
        check(count==729 && maxError<1e-8, "steady_requests_all_729_cases");
        System.out.println("COUPLED "+count+" "+maxError);
    }

    public static void main(String[] args) throws Exception {
        System.out.printf(java.util.Locale.ROOT, "MODEL %.2f %.2f %.2f %.3f %.2f %d %d %d %d %d %s%n",
            LIMIT_W,TARGET_C,TRIP_C,GAIN,SUPPLY,LINK_MS,MAX_SAMPLE_AGE,MAX_STEP,WORK_MS,PREHEAT_MS,
            String.join(",",java.util.Arrays.stream(Contact.values()).map(Enum::name).toList()));
        inputChecks();
        linkChecks();
        stateChecks();
        additionalChecks();
        timing();
        if (args.length>0) checkClimate(Path.of(args[0]));
        System.out.println("TOTAL "+passed+" PASS");
    }
}
