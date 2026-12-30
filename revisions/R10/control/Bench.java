// R10 host-only bench. All outputs are simulated numbers. No I/O to equipment.
package r10;
import java.util.Set;

final class Bench {
    enum Mode { OFF, ARMED, WORK, PREHEAT, SLEEP, FAULT }
    enum Action { WORK, PREHEAT, ACK, STOP, SLEEP }
    enum Contact { LOCAL_STOP, Z01, DEPLOYED, DRY, LIMIT_BACK, LIMIT_SEAT }
    static final long ARM_HOLD = 2000, ARM_WINDOW = 60000, WORK_MS = 1800000,
        PREHEAT_MS = 600000, LINK_MS = 1000, MAX_STEP = 350, MAX_SAMPLE_AGE = 250;
    static final double TARGET_C = 31, TRIP_C = 37, LIMIT_W = 20, GAIN = 0.15;
    // Equivalent ideal load for bench arithmetic only. No actual mat is selected.
    static final double SUPPLY = 12, EQUIVALENT_OHM = SUPPLY*SUPPLY/LIMIT_W;
    record Pair(double a, double b) {
        double max() { return Math.max(a, b); }
        String check() {
            if (!Double.isFinite(a) || !Double.isFinite(b) || Math.min(a,b) < -15 ||
                max() > 80) return "SENSOR";
            if (max() >= TRIP_C) return "OVERTEMP";
            if (Math.abs(a-b) > 8) return "MISMATCH";
            return "";
        }
        double request(double bus) {
            return Math.min(bus*bus/EQUIVALENT_OHM, LIMIT_W * Math.max(0, Math.min(1, GAIN*(TARGET_C-max()))));
        }
    }
    record Sample(long stamp, Pair back, Pair seat, double batteryV, double supplyV, boolean z01AuxClosed) {
        String check(long now) {
            if (stamp < 0 || stamp > now || now-stamp > MAX_SAMPLE_AGE) return "STALE_SAMPLE";
            if (!(batteryV >= 21 && batteryV <= 29.5 && supplyV >= 10.8 && supplyV <= 13.2))
                return "SUPPLY";
            if (back == null || seat == null) return "SENSOR";
            if (!back.check().isEmpty()) return back.check()+"_BACK";
            if (!seat.check().isEmpty()) return seat.check()+"_SEAT";
            return "";
        }
    }
    // A receipt is a freshness check on a closed, simulated link, not authentication.
    record Receipt(long boot, long seq, long issued) {}
    record Command(Action action, Receipt receipt) {}
    record Status(Receipt id, Mode mode, String fault, Sample sensors, boolean z01Closed,
                  boolean requestK1, boolean simulatedK1, double backW, double seatW) {
        boolean active() { return mode == Mode.WORK || mode == Mode.PREHEAT; }
    }

    // Simulated separate break circuit. Exercise it even with the controller stopped.
    static final class Cutout {
        private boolean requesting;
        private long lastBeat;
        private String latched = "";
        String observe(long now, Set<Contact> closed) {
            if (closed == null) return latched = "NO_CONTACTS";
            for (Contact c : Contact.values())
                if (!closed.contains(c)) return latched = c.name();
            if (requesting && (now < lastBeat || now-lastBeat > MAX_STEP)) latched = "WATCHDOG";
            return latched;
        }
        boolean closed(long now, Set<Contact> contacts) {
            return observe(now, contacts).isEmpty() && requesting;
        }
        private void step(long now, boolean request) {
            requesting = request;
            lastBeat = now;
        }
    }

    static final class Client {
        private final long boot;
        private long lastSeen;
        Client(long boot) { this.boot = boot; }
        // A new response alone can produce a receipt. No free-running PING.
        Command respond(Status s, long now, Action user) {
            if (user == Action.STOP || user == Action.SLEEP) return new Command(user, null);
            if (s == null || s.id == null || s.id.boot != boot || s.id.seq <= lastSeen ||
                    s.sensors == null || !s.sensors.check(s.id.issued).isEmpty() ||
                    !s.z01Closed || !s.sensors.z01AuxClosed ||
                    now < s.id.issued || now-s.id.issued >= LINK_MS) return null;
            lastSeen = s.id.seq;
            if (s.mode == Mode.ARMED && (user == Action.WORK || user == Action.PREHEAT))
                return new Command(user, s.id);
            return s.active() ? new Command(Action.ACK, s.id) : null;
        }
    }

    static final class Core {
        final Cutout gate = new Cutout();
        private Mode mode = Mode.OFF;
        private String fault = "";
        private final long boot;
        private long last = -1, seq, hold = -1, armedAt, startedAt, confirmedAt;
        private Receipt previous;
        private boolean released;
        Core(long boot) { this.boot = boot; }
        private boolean active() { return mode == Mode.WORK || mode == Mode.PREHEAT; }
        private void trip(String why) {
            if (mode != Mode.FAULT) fault = why;
            mode = Mode.FAULT;
            hold = -1;
            released = false;
        }

        Status tick(long now, Sample sample, Set<Contact> closed, boolean armDown, Command command) {
            closed = closed == null ? Set.of() : Set.copyOf(closed);
            String open = gate.observe(now, closed);
            String invalid = sample == null ? "NO_SAMPLE" : sample.check(now);
            if (invalid.isEmpty() && sample.z01AuxClosed != closed.contains(Contact.Z01))
                invalid = "Z01_DISAGREE";
            String problem = !invalid.isEmpty() ? invalid : open;
            // A historical trip can be cleared only by a fresh, valid local hold.
            boolean healthy = invalid.isEmpty() && closed.size() == Contact.values().length;
            boolean fresh = previous != null && command != null && previous.equals(command.receipt)
                && now >= previous.issued && now-previous.issued < LINK_MS;
            Action action = command == null ? null : command.action;
            boolean stop = action == Action.STOP || action == Action.SLEEP;
            boolean badTick = now < 0 || (last >= 0 && (now <= last || now-last > MAX_STEP));

            if (badTick && (active() || mode == Mode.ARMED)) trip("CLOCK_OR_STALL");
            else if (!healthy || (!open.isEmpty() && mode != Mode.FAULT)) trip(problem);
            else if (stop) {
                if (mode != Mode.FAULT) mode = action == Action.SLEEP ? Mode.SLEEP : Mode.OFF;
                hold = -1;
                released = false;
            } else if (active()) {
                if (now-confirmedAt >= LINK_MS) trip("NO_RECEIPT");
                else if (now-startedAt >= (mode == Mode.WORK ? WORK_MS : PREHEAT_MS)) mode = Mode.OFF;
                else if (fresh && action == Action.ACK) confirmedAt = previous.issued;
            } else if (mode == Mode.ARMED) {
                if (now-armedAt >= ARM_WINDOW) mode = Mode.OFF;
                else if (fresh && (action == Action.WORK || action == Action.PREHEAT)) {
                    mode = action == Action.WORK ? Mode.WORK : Mode.PREHEAT;
                    startedAt = now;
                    confirmedAt = previous.issued;
                }
            } else if (badTick) {
                released = false;
                hold = -1;
            } else if (!armDown) {
                released = true;
                hold = -1;
            } else if (released) {
                if (hold < 0) hold = now;
                if (now-hold >= ARM_HOLD) {
                    released = false;
                    gate.latched = "";
                    mode = Mode.ARMED;
                    fault = "";
                    armedAt = now;
                }
            }
            last = now;
            gate.step(now, active());
            boolean on = gate.closed(now, closed);
            previous = new Receipt(boot, ++seq, now);
            return new Status(previous, mode, fault, sample, closed.contains(Contact.Z01),
                              active(), on, on ? sample.back.request(sample.supplyV) : 0, on ? sample.seat.request(sample.supplyV) : 0);
        }
    }
}
