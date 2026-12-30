package h02;

import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import static h02.Guard.*;

/** H02 thermal bench. Two planes, no physiology. Every test has an unpowered twin. */
final class Field {
    static final String HEADER="zone,case,mm,dt_ms,limit_nodes,bus_V,R_ohm,room_C,fixture_C,patchX_mm,patchY_mm,width_mm,height_mm,ratio,Rin_patch,Rback_patch,lag_s,error_K,P_W,Q_J,off_s,reason,H_peak_C,cover_peak_C,ntc_at_H_C,array_at_H_C,underread_max_K,cover_300_C,passive_300_C,lift_300_K,lift_max_K,at_s,cover_postrise_K,H37_s,balance_J,K_W_K,mass_factor,trip_C,source_delay_ms,local_reduction,diagnostic_10s";
    static final Set<Permit> OK=Set.copyOf(EnumSet.allOf(Permit.class));
    static final int SECONDS=720;
    static String row(Object... xs){
        var s=new StringJoiner(",");
        for(Object x:xs)s.add(x instanceof Double d?Double.toString(Math.rint(d*1e7)/1e7):x.toString());
        return s.toString();
    }
    static final class Case {
        String name; int ms=100, mult=1;
        double grid=5,room=20,fixture=33,v=12,r=1,w=60,h=60,x=.5,y=.5,ratio=1,
                rin=.25,rb=.45,lag=5,bias=0,k=.006,mass=1;
        boolean freeze, fail, blind,ntcOnly,breakSource,ptc,pilot;
        double trip=34;
        Case(String name){this.name=name;}
        Case warm(double t){room=t;return this;}
        Case empty(){fixture=room;return this;}
        Case high(){v=13.2;r=.95;return this;}
        Case low(){v=10.8;r=1.05;return this;}
        Case patch(double f,double a,double b){ratio=f;rin=a;rb=b;return this;}
        Case press(){return patch(4,.05,.45);}
        Case trap(){return patch(4,.75,1.35);}
        Case near(double a,double b){x=a;y=b;return this;}
        Case size(double a,double b){w=a;h=b;return this;}
        Case stress(){high();warm(27);trap();mass=.5;k=.003;return this;}
        Case design(){trip=LIMIT_C;k=.012;return this;}
        Case loss(double kk){k=kk;return this;}
        Case ptc(){ptc=true;return this;}
        Case pilot(){pilot=true;return this;}
        Case source(){fail=true;breakSource=true;return this;}
        Case dense(){mult=2;return this;}
        Case late(){lag=15;bias=-1;return this;}
        Case stuck(){freeze=true;return this;}
        Case failed(){fail=true;return this;}
        Case bypass(){blind=true;return this;}
        Case noGrid(){ntcOnly=true;return this;}
        Case refine(double d,int m){grid=d;ms=m;return this;}
    }
    static List<Case> cases(){
        return List.of(
          new Case("pilot_strip").stress().size(10,160).patch(12,.75,1.35).design().loss(.0003).pilot(),
          new Case("local_normal").design().ptc(),
          new Case("local_strip").stress().size(10,160).patch(12,.75,1.35).design().loss(.0003).ptc(),
          new Case("local_strip_blind").stress().size(10,160).patch(12,.75,1.35).design().loss(.0003).ptc().bypass(),
          new Case("local_strip_blind_dx").stress().size(10,160).patch(12,.75,1.35).design().loss(.0003).ptc().bypass().refine(2.5,100),
          new Case("local_strip_no_limit").stress().size(10,160).patch(12,.75,1.35).design().loss(.0003).failed(),
          new Case("local_strip_triple").stress().size(10,160).patch(12,.75,1.35).design().loss(.0003).ptc().failed(),
          new Case("normal").design(),new Case("empty").empty().design(),new Case("empty_min").low().empty().design(),
          new Case("design_pressed4").press().design(), new Case("design_high_press").press().high().design(),
          new Case("design_stress").stress().design(),new Case("design_stress_late").stress().late().design(),
          new Case("design_corner").stress().near(0,0).design(),
          new Case("design_strip").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).design(),
          new Case("design_edge_strip").stress().size(10,160).patch(12,.75,1.35).near(0,0).design(),
          new Case("design_strip_late").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).late().design(),
          new Case("design_strip_dense").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).dense().design(),
          new Case("design_loss4").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).design().loss(.003),
          new Case("design_loss40").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).design().loss(.0003),
          new Case("design_threshold_only").stress().design().loss(.003),
          new Case("design_spreader_only").stress().loss(.012),
          new Case("design_frozen").stuck().design(),new Case("design_triple").stress().source().design(),
          new Case("design_triple_unprotected").stress().failed().design(),new Case("design_passive_loss").stress().design().loss(.0003).bypass(),
          new Case("design_strip_dx").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).design().refine(2.5,50),
          new Case("cold").warm(10).design(),new Case("warm").warm(27).design(),new Case("high").high().design(),
          new Case("low").low().design(),new Case("pressed4").press(),new Case("pressed4_high").press().high(),
          new Case("trapped4").trap().high(),new Case("both_frozen").stuck(),
          new Case("frozen_stress").stuck().stress(),new Case("stress").stress(),
          new Case("stress_no_grid").stress().noGrid(),new Case("stress_late").stress().late(),
          new Case("stress_dense").stress().dense(),new Case("stress_dense_late").stress().dense().late(),
          new Case("corner").stress().near(0,0),new Case("corner_dense").stress().near(0,0).dense(),
          new Case("edge").stress().near(.5,1),new Case("off_axis").stress().near(.6,2./3),
          new Case("strip").stress().size(10,160).patch(12,.75,1.35).near(.4,.5),
          new Case("strip_dense").stress().size(10,160).patch(12,.75,1.35).near(.4,.5).dense(),
          new Case("strip_late").stress().size(10,160).patch(12,.75,1.35).near(.4,.5).dense().late(),
          new Case("strip_between").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).dense(),
          new Case("blind_strip").stress().size(10,160).patch(12,.75,1.35).near(.5,.5).dense().bypass(),
          new Case("triple_no_source_trip").stress().failed(),
          new Case("baseline_dx").design().refine(2.5,100),new Case("baseline_dt").design().refine(5,50),
          new Case("pressed4_dx").press().refine(2.5,100),new Case("pressed4_dt").press().refine(5,50),
          new Case("stress_dx").stress().refine(2.5,100),new Case("stress_dt").stress().refine(5,50));
    }
    record Probe(int p,int stride,double a,double b){
        static Probe at(double x,double y,double dx,int stride){
            double u=x/dx-.5,v=y/dx-.5;int i=(int)u,j=(int)v;
            return new Probe(j*stride+i,stride,u-i,v-j);
        }
        double read(double[] field){
            return (1-b)*((1-a)*field[p]+a*field[p+1])+b*((1-a)*field[p+stride]+a*field[p+stride+1]);
        }
    }
    static double span(double a,double b,double c,double d){return Math.max(0,Math.min(b,d)-Math.max(a,c));}
    static String run(boolean back,Case a,Path out)throws Exception{
        int L=back?320:260, W=400,zone=back?1:2;
        String id=back?"back":"seat";
        double d=a.grid,dt=a.ms*.001,area=d*d*1e-6;
        int nx=(int)(L/d),ny=(int)(W/d),n=nx*ny;
        double ch=1500*a.mass,co=800*a.mass,kd=a.k/area,go=10;
        if(dt*(4*kd+20+1/.45)>=ch || dt*(20+go)>=co)throw new AssertionError("explicit stability");
        double[] h=new double[n],o=new double[n],next=new double[n],gi=new double[n],gb=new double[n],q=new double[n];
        // Passive trajectory at every cell is spatially constant only for uniform contact.
        double[] fraction=new double[n];Arrays.fill(fraction,1.);
        double[] hp=new double[n],op=new double[n],np=new double[n];
        for(double[] field:new double[][]{h,o,hp,op})Arrays.fill(field,a.room);
        double cx=Math.max(20+a.w/2,Math.min(L-20-a.w/2,20+a.x*(L-40)));
        double cy=Math.max(20+a.h/2,Math.min(W-20-a.h/2,20+a.y*(W-40)));
        double total=0;
        for(int j=0;j<ny;j++)for(int i=0;i<nx;i++){
            int p=j*nx+i;
            double x=i*d,y=j*d;
            double f=span(x,x+d,cx-a.w/2,cx+a.w/2)*span(y,y+d,cy-a.h/2,cy+a.h/2)/(d*d);
            double active=span(x,x+d,20,L-20)*span(y,y+d,20,W-20)/(d*d);
            q[p]=active+(a.ratio-1)*f;total+=q[p]*area;
            gi[p]=f/a.rin+(1-f)/.25;gb[p]=f/a.rb+(1-f)/.45;
        }
        if(Math.abs(total-((L-40)*(W-40)+(a.ratio-1)*a.w*a.h)*1e-6)>1e-9)throw new AssertionError("active area");
        for(int i=0;i<n;i++)q[i]/=total;
        int cols=(back?5:4)*a.mult,rows=6*a.mult;
        Probe[] array=new Probe[cols*rows];
        for(int i=0;i<cols;i++)for(int j=0;j<rows;j++)
            array[i*rows+j]=Probe.at(20+(i+.5)*(L-40)/cols,20+(j+.5)*360/rows,d,nx);
        double[] val=new double[array.length];Arrays.fill(val,a.room);
        Probe pa=Probe.at(L*.25,W*.5,d,nx),pb=Probe.at(L*.75,W*.5,d,nx);
        double u=a.room,v=u,g=u,ntcAlpha=-Math.expm1(-dt/8),alpha=-Math.expm1(-dt/a.lag);
        double peakH=u,peakO=u,currentH=u,currentO=u,baseO=u,atPeak=u,atGuard=g,maxGap=0;
        double cut=-1,ocut=0,rise=0,wMax=0,energy=0,net=0,first37=-1,at300=0,base300=0,liftMax=0,liftTime=0;
        String reason="CURRENT_PERSISTS";
        var guard=new Guard(a.trip);
        // Endpoint loads include an assumed ID error directed toward nominal.
        double measuredB=56*a.r+Math.signum(1-a.r)*.25, measuredS=68*a.r+Math.signum(1-a.r)*.25;
        var supply=new Source(a.pilot);
        Pair other=new Pair(20,20);
        int stuck=0;
        var stage=Power.evaluate(0,false,a.v,56,68,0,0);
        StringBuilder log=new StringBuilder("s,H_C,cover_C,passive_C,delta_peak_C,ntc_C,limit_C,W,energy_J,request,reason\n");
        for(int step=-2;step<=SECONDS*1000/a.ms;step++){
            long now=(step+2L)*a.ms;
            double t=step*dt;
            Pair measured=a.freeze?new Pair(a.room,a.room):new Pair(u,v);
            double seen=a.blind||a.ntcOnly?a.room:g+a.bias;
            var reading=new Reading(back?measured:other,back?other:measured,seen,now);
            var in=new Input(now,reading,a.v,OK,stage.feedback(),step==-1,step==0,a.pilot&&t>=10,zone,measuredB,measuredS);
            int demand=guard.tick(in);
            if(a.fail&&step>=0)stuck=back?11:21;
            boolean connected=supply.tick(now,guard.mode()==Mode.RUN,guard.mode()==Mode.FAULT||guard.mode()==Mode.COOL,stage.feedback());
            // Hypothesis: local parallel microdomains can only reduce conductance, with no
            // redistribution to neighbouring regions. Unknown material; NOT a selected part.
            double conductivity=1;
            if(a.ptc){
                conductivity=0;
                for(int p=0;p<n;p++){
                    double taper=Math.max(0,Math.min(1,(h[p]-29.)/6.));
                    fraction[p]=1-.99*taper;
                    conductivity+=q[p]*area*fraction[p];
                }
            }
            double supplyV=(connected || (a.fail&&!a.breakSource))?a.v:0;
            stage=Power.evaluate(demand,guard.energized(now),supplyV,
                    56*a.r/(back?conductivity:1),68*a.r/(back?1:conductivity),stuck,0);
            double watts=stage.totalW(), coldWatts=watts/conductivity;
            if(step<0)continue;
            if(step==0 && watts==0)throw new AssertionError("not started: "+guard.reason());
            if(cut<0&&watts==0){cut=t;ocut=currentO;reason=guard.reason();}
            if(cut>=0){rise=Math.max(rise,currentO-ocut);if(watts>0)throw new AssertionError("restart");}
            if(currentH>=37&&first37<0)first37=t;
            if(currentH>peakH){peakH=currentH;atPeak=measured.max();atGuard=seen;}
            maxGap=Math.max(maxGap,currentH-seen);
            peakO=Math.max(peakO,currentO);
            if(currentO-baseO>liftMax){liftMax=currentO-baseO;liftTime=t;}
            if(t==300){at300=currentO;base300=baseO;}
            wMax=Math.max(wMax,watts);
            if(step*a.ms%1000==0)log.append(row(t,currentH,currentO,baseO,currentO-baseO,measured.max(),seen,watts,energy,demand,guard.reason())).append('\n');
            if(t>=SECONDS)break;
            currentH=currentO=baseO=-100;
            double flux=0;
            for(int j=0;j<ny;j++)for(int i=0;i<nx;i++){
                int p=j*nx+i,l=i==0?p:p-1,r=i==nx-1?p:p+1,b=j==0?p:p-nx,f=j==ny-1?p:p+nx;
                double z=h[p],zp=hp[p];
                double inter=(z-o[p])*gi[p],ip=(zp-op[p])*gi[p],loss=(z-a.room)*gb[p],up=(o[p]-a.fixture)*go;
                next[p]=z+dt/ch*(coldWatts*q[p]*fraction[p]+kd*(h[l]+h[r]+h[b]+h[f]-4*z)-inter-loss);
                np[p]=zp+dt/ch*(kd*(hp[l]+hp[r]+hp[b]+hp[f]-4*zp)-ip-(zp-a.room)*gb[p]);
                o[p]+=dt/co*(inter-up);op[p]+=dt/co*(ip-(op[p]-a.fixture)*go);
                currentH=Math.max(currentH,next[p]);currentO=Math.max(currentO,o[p]);baseO=Math.max(baseO,op[p]);
                flux+=loss+up;
            }
            energy+=watts*dt;net+=dt*(watts-area*flux);
            double[] tmp=h;h=next;next=tmp;tmp=hp;hp=np;np=tmp;
            u+=ntcAlpha*(pa.read(h)-u);v+=ntcAlpha*(pb.read(h)-v);
            g=-100;
            for(int m=0;m<val.length;m++){val[m]+=alpha*(array[m].read(h)-val[m]);g=Math.max(g,val[m]);}
        }
        double stored=0;
        for(int i=0;i<n;i++)stored+=area*((h[i]-a.room)*ch+(o[i]-a.room)*co);
        if(!Double.isFinite(stored+net+liftMax)||Math.abs(stored-net)>1e-5)throw new AssertionError("energy");
        if((a.fail&&!a.breakSource)!=(cut<0)||(!a.fail&&cut>300))throw new AssertionError("one shot");
        Files.writeString(out.resolve("traces/"+id+"_"+a.name+".csv"),log);
        return row(id,a.name,d,a.ms,a.ntcOnly?0:array.length,a.v,(back?56:68)*a.r,a.room,a.fixture,cx,cy,a.w,a.h,a.ratio,
            a.rin,a.rb,a.lag,a.bias,wMax,energy,cut,reason,peakH,peakO,atPeak,atGuard,maxGap,at300,base300,at300-base300,
            liftMax,liftTime,rise,first37,stored-net,a.k,a.mass,a.trip,a.breakSource?Source.DELAY_MS:-1,a.ptc,a.pilot);
    }
    public static void main(String[] args)throws Exception{
        Path out=Path.of(args[0]);Files.createDirectories(out.resolve("traces"));
        var pool=Executors.newFixedThreadPool(4);
        try{
            List<Future<String>> pending=new ArrayList<>();
            for(boolean b:new boolean[]{true,false})for(Case a:cases())pending.add(pool.submit(()->run(b,a,out)));
            List<String> lines=new ArrayList<>(List.of(HEADER));
            for(var f:pending)lines.add(f.get());
            Files.write(out.resolve("thermal.csv"),lines);
            System.out.println("Field cases with unpowered twins: "+pending.size());
        } finally{pool.shutdownNow();}
    }
}
