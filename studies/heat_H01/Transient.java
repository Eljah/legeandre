package r10;

import static r10.Bench.*;
import java.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.concurrent.*;

/** Offline sensitivity study. Heat capacities, contacts, spatial faults and NTC positions
 * are hypotheses. No I/O to any heater. Temperatures are layers, not human tissue. */
public final class Transient {
    static final int END = 2400;
    static final String COLS = "zone,scenario,grid_mm,dt_ms,mode,ambient_C,boundary_C,patch_ratio,patch_x_fraction,patch_width_mm,patch_Rin,patch_Rback,Ch,Co,K,lag_s,offset_C,bus_V,peak_H_C,t_peak_H_s,peak_O_C,t_peak_O_s,first_H37_s,first_O37_s,duration_H37_s,duration_O37_s,ntc_at_H_peak_C,peak_ntc_C,peak_power_W,energy_Wh,cut_s,cause,postcut_rise_O_K,postcut_lag_s,energy_error_J,active_m2,command_cap_W,patch_center_x_mm,guard_threshold_C";
    static final String TS="s,max_H_C,max_O_C,NTC_A_C,NTC_B_C,command_W,actual_W,source_energy_Wh";
    static final class Case {
        String id;
        int ms=250;
        double cap=20,dx=5, amb=20, boundary=33, factor=1, center=.5, width=60, rin=.25, rb=.45,
            ch=1500, co=800, k=.006, lag=8, offset=0, bus=12;
        boolean bothFrozen,oneFrozen,shortKey,guard,preheat,stuckRelay, moveB;
        Case(String name) { id=name; }
        Case fold(double f){factor=f;return this;}
        Case cap(double watts){cap=watts;return this;}
        Case shift(){center=.75;return this;}
        Case seam(){center=-1;return this;}
        Case cold(){amb=10;return this;}
        Case air(){preheat=true;boundary=amb;return this;}
        Case near(){center=.25;return this;}
        Case lag(double d){lag=d;return this;}
        Case offset(double d){offset=d;return this;}
        Case trap(){rin=.75;rb=1.35;return this;}
        Case pressed(){rin=.05;return this;}
        Case freeze(boolean both){bothFrozen=both;oneFrozen=!both;return this;}
        Case shorted(boolean weld){shortKey=true;stuckRelay=weld;bus=13.2;return this;}
        Case protect(){guard=true;return this;}
        Case bCenter(){moveB=true;return this;}
        Case grid(double d,int t){dx=d;ms=t;return this;}
        Case mass(double f){ch*=f;co*=f;return this;}
        Case spread(double f){k*=f;return this;}
        Case reach(double d){width=d;return this;}
        Case warm(){amb=25;return this;}
    }
    static List<Case> matrix(){
        return List.of(new Case("reference"),new Case("winter").cold(),new Case("warm").warm(),
            new Case("preheat").air(),new Case("preheat_trap").air().fold(2).trap(),
            new Case("patch2").fold(2),new Case("patch3").fold(3),new Case("patch4").fold(4),
            new Case("patch4_moveB").fold(4).bCenter(),new Case("patch4_near").fold(4).near(),
            new Case("winter_patch2").fold(2).cold(),new Case("trapped").trap(),
            new Case("trapped2").fold(2).trap(),new Case("winter_trapped2").cold().fold(2).trap(),
            new Case("pressed2").fold(2).pressed(),new Case("pressed4").fold(4).pressed(),
            new Case("offset").offset(-2),new Case("offset_trap2").offset(-2).trap().fold(2),
            new Case("lag60").lag(60),new Case("one_frozen").freeze(false),new Case("both_frozen").freeze(true),
            new Case("both_frozen_guard").freeze(true).protect(),new Case("short").shorted(false),
            new Case("short_weld").shorted(true),new Case("short_weld_guard").shorted(true).protect(),
            new Case("trapped2_guard").fold(2).trap().protect(),
            new Case("patch4_guard").fold(4).protect(),new Case("trapped2_light").fold(2).trap().mass(.5),
            new Case("trapped2_heavy").fold(2).trap().mass(2),
            new Case("trapped2_lowK").fold(2).trap().spread(.5),
            new Case("trapped2_highK").fold(2).trap().spread(2),
            new Case("trapped2_narrow").fold(2).trap().reach(30),
            new Case("trapped2_wide").fold(2).trap().reach(90),
            new Case("refinement_dt").fold(2).trap().grid(5,125),
            new Case("refinement_dx").fold(2).trap().grid(2.5,250),
            new Case("pressed4_dt").fold(4).pressed().grid(5,125),
            new Case("pressed4_dx").fold(4).pressed().grid(2.5,250),
            new Case("pressed4_guard").fold(4).pressed().protect(),
            new Case("pressed4_center").fold(4).pressed().bCenter(),
            new Case("pressed4_shift").fold(4).pressed().bCenter().shift(),
            new Case("pressed4_cap10").fold(4).pressed().cap(10),
            new Case("pressed4_cap5").fold(4).pressed().cap(5),
            new Case("frozen_cap10").freeze(true).cap(10),
            new Case("frozen_cap5").freeze(true).cap(5),
            new Case("short_weld_cap5").shorted(true).cap(5),
            new Case("seam2").seam().fold(2).reach(50).pressed(),
            new Case("seam4").seam().fold(4).reach(50).pressed(),
            new Case("seam4_winter").seam().fold(4).reach(50).pressed().cold());
    }
    static double overlap(double a,double b,double c,double d){return Math.max(0,Math.min(b,d)-Math.max(a,c));}
    static String row(Object... fields) {
        var out=new StringJoiner(",");
        for(Object o:fields) out.add(o instanceof Double ? Double.toString(Math.rint(((Double)o)*1e8)/1e8) : String.valueOf(o));
        return out.toString();
    }
    // Bilinear readout at fixed physical locations, independent of resolution.
    static double ntc(double[] h,int nx,int ny,double x){
        double col=nx*x-.5, line=(ny-1)*.5;
        int i=(int)col,j=(int)line,p=j*nx+i;
        double a=col-i,b=line-j;
        return (h[p]*(1-a)+h[p+1]*a)*(1-b)+(h[p+nx]*(1-a)+h[p+1+nx]*a)*b;
    }
    static String run(Case a, boolean back,Path out)throws IOException{
        String zone=back?"back":"seat";
        double dt=a.ms*.001,d=a.dx*.001, area=d*d, length=back?.500:.365, width=.420;
        int nx=(int)Math.round(length/d),ny=(int)Math.round(width/d),n=nx*ny;
        if(Math.abs(nx*d-length)+Math.abs(ny*d-width)>1e-10)throw new AssertionError();
        double[] h=new double[n],o=new double[n],hn=new double[n],power=new double[n],gb=new double[n],gi=new double[n];
        Arrays.fill(h,a.amb); Arrays.fill(o,a.amb);
        double total=0, active=0, kd=a.k/area,go=10; // 1/0.10 m² K/W
        // Seam stations measured by placement/run.py. Checked against the published geometry.
        double radius=a.width/2000.,cx=a.center<0?(back?.3653993157:.0483080663):length*a.center,cy=width*.5;
        if(cx-radius<.02 || cx+radius>length-.02)throw new AssertionError("patch outside heater");
        for(int y=0;y<ny;y++) for(int x=0;x<nx;x++){
            int p=y*nx+x;
            double main=overlap(x*d,x*d+d,.02,length-.02)*overlap(y*d,y*d+d,.02,width-.02);
            double local=overlap(x*d,x*d+d,cx-radius,cx+radius)*overlap(y*d,y*d+d,cy-radius,cy+radius);
            double f=local/area;
            active+=main;
            total+=power[p]=(main+(a.factor-1)*local)/area;
            gi[p]=(1-f)/.25+f/a.rin; gb[p]=(1-f)/.45+f/a.rb;
            if(dt*(4*kd+gi[p]+gb[p])>=a.ch || dt*(go+gi[p])>=a.co)
                throw new AssertionError("Explicit time step too large");
        }
        if(Math.abs(active-(back?.1748:.1235))>1e-9)throw new AssertionError("area");
        for(int i=0;i<n;i++)power[i]/=total*area;
        // Comm links and dry contacts healthy. The companion channel is warm, with no request.
        var nc=EnumSet.allOf(Contact.class);
        Core core=new Core(17); Client user=new Client(17);
        Pair idle=new Pair(32,32);
        long start=2000+2L*a.ms;
        double ta=a.amb,tb=ta, alpha=-Math.expm1(-dt/a.lag);
        Pair first=new Pair(ta+a.offset,tb+a.offset);
        Status s=null;
        for(long t=0;t<start;t+=a.ms) s=core.tick(t,new Sample(t,back?first:idle,back?idle:first,25.6,a.bus,true),nc,t>0,null);
        if(s.mode()!=Mode.ARMED)throw new AssertionError("ARM");
        double peakH=-100,peakO=-100,phTime=0,poTime=0,peakN=-100,readAtH=0,maxW=0,
            crossingH=-1,crossingO=-1,aboveH=0,aboveO=0,cut=-1,cutO=0,afterO=0,lagO=0,
            in=0,net=0,maxH=a.amb,maxO=a.amb;
        String reason="NONE";
        boolean latched=false;
        var history=new StringBuilder(TS+"\n");
        double[] map=null;
        for(int step=0;step<=END*1000/a.ms;step++){
            long now=start+step*(long)a.ms;
            double time=step*dt;
            Pair sample=new Pair((a.bothFrozen||a.oneFrozen?a.amb:ta)+a.offset,(a.bothFrozen?a.amb:tb)+a.offset);
            var action=step==0?(a.preheat?Action.PREHEAT:Action.WORK):null;
            s=core.tick(now,new Sample(now,back?sample:idle,back?idle:sample,25.6,a.bus,true),nc,false,user.respond(s,now,action));
            if(a.guard && maxH>=TRIP_C)latched=true; // Ideal separate series break, zero lag at any cell.
            double requested=Math.min(a.cap,back?s.backW():s.seatW());
            double watts=latched?0:a.shortKey && (s.simulatedK1()||a.stuckRelay)?a.bus*a.bus/EQUIVALENT_OHM:requested;
            if(step==0&&(!s.simulatedK1()||watts<=0))throw new AssertionError("START");
            if(cut<0 && (latched||(!s.simulatedK1() && !(a.shortKey&&a.stuckRelay)))){
                cut=time;cutO=afterO=maxO;reason=latched?"IDEAL_GUARD":s.mode()==Mode.FAULT?s.fault():"TIMER";
            }
            if(cut>=0&&maxO>afterO){afterO=maxO;lagO=time-cut;}
            if(!Double.isFinite(maxH+maxO+watts+sample.max()))throw new AssertionError("nonfinite");
            if(maxH>peakH){peakH=maxH; phTime=time; readAtH=sample.max();}
            if(maxO>peakO){peakO=maxO;poTime=time;}
            if(maxH>=TRIP_C && crossingH<0)crossingH=time;
            if(maxO>=TRIP_C && crossingO<0)crossingO=time;
            peakN=Math.max(peakN,sample.max());maxW=Math.max(maxW,watts);
            if((step*a.ms)%10000==0)history.append(row(time,maxH,maxO,sample.a(),sample.b(),requested,watts,in/3600)).append('\n');
            if(time==110 && a.id.equals("pressed4"))map=h.clone();
            if(time>=END) break;
            if(maxH>=TRIP_C)aboveH+=dt;
            if(maxO>=TRIP_C)aboveO+=dt;
            maxH=maxO=-100;
            double outFlux=0;
            for(int y=0;y<ny;y++) for(int x=0;x<nx;x++){
                int p=y*nx+x;
                double film=h[p],cover=o[p];
                double lap=(x==0?0:h[p-1]-film)+(x==nx-1?0:h[p+1]-film)
                           +(y==0?0:h[p-nx]-film)+(y==ny-1?0:h[p+nx]-film);
                double inter=(film-cover)*gi[p],down=(film-a.amb)*gb[p],up=(cover-a.boundary)*go;
                double nh=film+dt/a.ch*(watts*power[p]+kd*lap-inter-down);
                double no=cover+dt/a.co*(inter-up);
                hn[p]=nh;o[p]=no;maxH=Math.max(maxH,nh);maxO=Math.max(maxO,no);
                outFlux+=up+down;
            }
            in+=watts*dt;net+=(watts-outFlux*area)*dt;
            double[] tmp=h;h=hn;hn=tmp;
            ta+=alpha*(ntc(h,nx,ny,.25)-ta);
            tb+=alpha*(ntc(h,nx,ny,a.moveB?.5:.75)-tb);
        }
        double energy=0;
        for(int p=0;p<n;p++)energy+=area*((h[p]-a.amb)*a.ch+(o[p]-a.amb)*a.co);
        if(!Double.isFinite(energy)||Math.abs(energy-net)>1e-5)throw new AssertionError("energy "+(energy-net));
        if(map!=null){
            try(var w=Files.newBufferedWriter(out.resolve(zone+"_110s.csv"))){
                for(int y=0;y<ny;y++){
                    for(int x=0;x<nx;x++){if(x>0)w.write(",");w.write(Double.toString(map[y*nx+x]));}
                    w.newLine();
                }
            }
        }
        Files.writeString(out.resolve("traces").resolve(zone+"_"+a.id+".csv"),history);
        return row(zone,a.id,a.dx,a.ms,a.preheat?"PREHEAT":"WORK",a.amb,a.boundary,a.factor,cx/length,a.width,a.rin,a.rb,a.ch,a.co,a.k,
            a.lag,a.offset,a.bus,peakH,phTime,peakO,poTime,crossingH,crossingO,aboveH,aboveO,readAtH,peakN,maxW,in/3600,cut,reason,afterO-cutO,lagO,energy-net,active,a.cap,cx*1000,a.guard?TRIP_C:-1);
    }
    public static void main(String[] args)throws Exception{
        Path out=Path.of(args[0]);Files.createDirectories(out.resolve("traces"));
        var pool=Executors.newFixedThreadPool(4);
        var tasks=new ArrayList<Future<String>>();
        try{
            for(boolean back:new boolean[]{false,true})for(Case c:matrix())
                tasks.add(pool.submit(()->run(c,back,out)));
            var lines=new ArrayList<String>();lines.add(COLS);
            for(var f:tasks)lines.add(f.get());
            Files.write(out.resolve("transient.csv"),lines);
            System.out.println((lines.size()-1)+" transient cases");
        }finally{pool.shutdownNow();}
    }
}
