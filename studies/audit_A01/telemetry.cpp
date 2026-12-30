// Characterize R02 as shipped. No GPIO, BLE or actual heaters are accessed.
#include "ControlCore.hpp"
#include <cassert>
#include <iostream>
using namespace husky;
int main() {
    Controller c;
    Input i;
    assert(c.localArm(i, 0) && c.command("H1 START 34", i, 0));
    // Android MainActivity.heartbeat continues to send PING despite missing notifications.
    // Model one-way loss for 12 seconds. Then stop PING as a control.
    for (unsigned t=100; t<=17000; t+=100) {
        i.sampledMs=t;
        if (t<=12000 && t%1000==0) c.command("H1 PING",i,t);
        c.step(i,t);
        if (t==12000 || t==16900 || t==17000) {
            std::cout << "one_way_loss t_ms=" << t << " mode=" << c.modeName()
                      << " relay_request=" << c.output().relay << " fault=" << c.fault() << "\n";
            assert(c.output().relay == (t<17000));
        }
    }
    assert(std::strcmp(c.fault(),"LINK_TIMEOUT")==0);
    // Primary vs secondary sensor and status sent to the UI.
    Controller b;
    i.c[0]=32; i.c[1]=39; i.sampledMs=0;
    assert(b.localArm(i,0) && b.command("H1 START 34",i,0));
    b.step(i,0);
    char line[192]; b.status(line,sizeof line,i);
    std::cout << "sensor_pair_0=32,39 output=" << line;
    assert(b.output().duty[0]==0 && b.mode()==Mode::WORK);
    i.c[1]=40; i.sampledMs=100; b.step(i,100);
    b.status(line,sizeof line,i);
    std::cout << "sensor_pair_0=32,40 output=" << line;
    assert(b.mode()==Mode::FAULT && !b.output().relay);
}
