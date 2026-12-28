// Shared by the EA and the offline C++ test harness. No I/O or order functions.
struct Signal10 {
   string symbol;
   string mode;
   long closeTime;
   int offset;
   int side;
   double reference;
   double anchor;
   double target[3];
};
struct Book10 {
   double equity;
   double balance;
   double opening;
   double losses;
   double riskPct;
   double dailyPct;
   double lotCap;
   double commission;
   int attempts;
   int maxAttempts;
};
struct Contract10 {
   double tick;
   double bid;
   double ask;
   double minDistance;
   double minLot;
   double step;
   double maxLot;
};
struct Plan10 {
   double entry;
   double worst;
   double stop;
   double lossExit;
   double risk;
   double budget;
   double lots;
   double vol[3];
   int count;
};

bool Positive10(double x) { return MathIsValidNumber(x) && x>0; }
bool OnGrid10(double x,double step) {
   return Positive10(step) && Positive10(x) && MathAbs(x/step-MathRound(x/step)) < 0.000001;
}
bool Account10(bool demo,bool hedge,bool usd,bool server,bool match,bool connected) {
   return demo && hedge && usd && server && match && connected;
}
bool Ready10(bool send,bool ea,bool terminal,bool program,bool account,bool expert) {
   return send && ea && terminal && program && account && expert;
}
bool Timely10(long current,long closeTime,long tickUTC,int offset) {
   return (offset==7200 || offset==10800) && closeTime>0 && closeTime%60==0 &&
          current>=closeTime && current-closeTime<=15 &&
          tickUTC>=closeTime && tickUTC<=current+2 && current-tickUTC<=5;
}
bool Window10(int year,int month,int day,int weekday,int hour,int minute) {
   // US rules since 2007. For the morning window the UTC date is also the NY date.
   if(year<2007 || weekday<1 || weekday>5) return false;
   int sunday=day-weekday;
   bool summer=(month>3 && month<11) || (month==3 && sunday>=8) || (month==11 && sunday<1);
   int ny=60*(hour-(summer ? 4 : 5))+minute;
   return ny>570 && ny<=660;
}
bool Limits10(const Book10 &b) {
   return Positive10(b.riskPct) && b.riskPct<=0.5 && b.dailyPct>=b.riskPct && b.dailyPct<=2.0 &&
          Positive10(b.lotCap) && b.lotCap<=5 && MathIsValidNumber(b.commission) &&
          b.commission>=0 && b.commission<=1000 && b.maxAttempts>=1 && b.maxAttempts<=4;
}
double Budget10(const Book10 &b) {
   if(!Limits10(b) || !Positive10(b.equity) || !Positive10(b.balance) || !Positive10(b.opening) ||
      !MathIsValidNumber(b.losses) || b.losses<0 || b.attempts<0 || b.attempts>=b.maxAttempts) return 0;
   double base=MathMin(b.balance,MathMin(b.equity,b.opening));
   double remaining=base*b.dailyPct/100.0-b.losses;
   return MathMax(0.0,MathMin(base*b.riskPct/100.0,remaining));
}
bool Prices10(const Signal10 &s,const Contract10 &c,Plan10 &p) {
   if((s.side!=1 && s.side!=-1) || !Positive10(c.bid) || !Positive10(c.ask) || c.ask<c.bid ||
      !OnGrid10(s.reference,c.tick) || !OnGrid10(s.anchor,c.tick) ||
      !MathIsValidNumber(c.minDistance) || c.minDistance<0 || (s.reference-s.anchor)*s.side<0) return false;
   p.entry=(s.side==1 ? c.ask : c.bid);
   p.stop=s.anchor-s.side*2*c.tick;
   p.worst=p.entry+s.side*2*c.tick;
   p.lossExit=p.stop-s.side*2*c.tick;
   double distance=(p.entry-p.stop)*s.side;
   if(!Positive10(p.lossExit) || !Positive10(distance) || (c.ask-c.bid)>0.25*distance ||
      MathAbs(p.entry-s.reference)>0.20*distance ||
      ((s.side==1 ? c.bid : c.ask)-p.stop)*s.side<c.minDistance) return false;
   p.count=(s.target[2]==0 ? 2 : 3);
   double prev=p.worst;
   for(int i=0;i<p.count;i++) {
      if(!OnGrid10(s.target[i],c.tick) || (s.target[i]-prev)*s.side<=0 ||
         (s.target[i]-p.worst)*s.side<c.minDistance) return false;
      prev=s.target[i];
   }
   return true;
}
bool Allocate10(const Book10 &b,const Contract10 &c,double unitLoss,Plan10 &p) {
   p.budget=Budget10(b);
   if(!Positive10(p.budget) || !Positive10(unitLoss) || !OnGrid10(c.minLot,c.step) ||
      !Positive10(c.maxLot) || c.maxLot<c.minLot || p.count<2 || p.count>3) return false;
   double cap=MathMin(c.maxLot,MathMin(b.lotCap,p.budget/unitLoss));
   if(!Positive10(cap) || cap/c.step>10000000) return false;
   int total=(int)MathFloor(cap/c.step+0.000000001);
   int mn=(int)MathRound(c.minLot/c.step);
   if(total<2*mn) return false;
   // Rounded cumulative percentages preserve the total number of whole volume steps.
   int a=total/2, b2=total-a, d=0;
   if(p.count==3) {
      int first=(total*50+50)/100;
      int second=(total*80+50)/100-first;
      int third=total-first-second;
      if(first>=mn && second>=mn && third>=mn) { a=first; b2=second; d=third; }
      else p.count=2;
   }
   p.vol[0]=NormalizeDouble(a*c.step,8);
   p.vol[1]=NormalizeDouble(b2*c.step,8);
   p.vol[2]=NormalizeDouble(d*c.step,8);
   p.lots=NormalizeDouble(total*c.step,8);
   p.risk=unitLoss*p.lots;
   if(p.lots>cap+1e-9 || p.risk>p.budget+1e-8) return false;
   double sum=0;
   for(int i=0;i<p.count;i++) {
      if(p.vol[i]<c.minLot || p.vol[i]>c.maxLot || !OnGrid10(p.vol[i],c.step)) return false;
      sum+=p.vol[i];
   }
   return MathAbs(sum-p.lots)<1e-9;
}
bool Confirm10(bool submitted,bool done,bool identified,bool protectedLeg,
               double requested,double received,double fill,double worst,int side) {
   return submitted && done && identified && protectedLeg && Positive10(received) &&
          MathAbs(requested-received)<1e-9 && Positive10(fill) && (fill-worst)*side<=1e-8;
}
