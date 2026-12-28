// Test paths include the actual OnTimer -> Parse10 -> Process10 -> Execute10 logic.
void reset10(bool arm=true){
   broker=Fake{};
   EnableDemoOrders=arm;ExpectedDemoLogin=arm?broker.login:0;
   RiskPercent=0.25;DailyLossPercent=1;MaxSetups=2;MaxTotalLots=1;CostPerLot=0.25;
   seen10[0]="";seen10[1]="";blocked10=false;sessionKey="";instanceLock=INVALID_HANDLE;
}
void start10(){
   long t=broker.t;broker.t=BASE-15;
   assert(OnInit()==INIT_SUCCEEDED);broker.t=t;
}
string message10(string sym="US100.F",string levels="1|20042|20018|20064|20078|0"){
   return "ICT10|"+sessionKey+"|"+mode10+"|"+host+"|"+sym+"|"+std::to_string(broker.bar)+"|10800|"+levels+"|END";
}
void submit10(string levels="1|20042|20018|20064|20078|0",string sym="US100.F"){
   broker.files[DIR10+sym+".txt"]=message10(sym,levels);OnTimer();
}
void advance10(){broker.t+=60;broker.tick+=60;broker.bar+=60;broker.legs.clear();}
int main(){
   int cases=0;
   reset10(false);start10();submit10();assert(!broker.checkCount && !broker.sendCount);cases++;
   reset10();CostPerLot=2.50;start10();submit10();assert(!broker.sendCount);cases++;
   reset10();start10();broker.files[DIR10+"US100.F.txt"]=WIRE;OnTimer();
   assert(broker.sendCount==2 && broker.legs[0].tp==20064 && broker.legs[1].tp==20078);
   assert(broker.legs[0].sl==20017.5 && broker.legs[1].sl==20017.5);
   assert(!FileIsExist(HALT10,FILE_COMMON));cases++;
   double total=broker.legs[0].volume+broker.legs[1].volume;
   assert(total*26.25<=25 && total>=0.94);
   std::cout<<"Mock BUY | lots "<<total<<" | stop 20017.50 | TP 20064 and 20078 | budget USD 25 | modeled USD "<<total*26.25<<"\n";
   OnTimer();assert(broker.sendCount==2);cases++;
   broker.legs.clear();submit10("1|20042|20018|20064|20078|0","US500.F");assert(broker.sendCount==2);cases++;
   // Force a second read after reconnecting. The file ledger remains authoritative.
   seen10[0]="";submit10();assert(broker.sendCount==2);cases++;
   advance10();submit10();assert(broker.sendCount==4);advance10();submit10();assert(broker.sendCount==4);cases++;
   reset10();start10();submit10("1|20042|20018|20064|20078|20120");assert(broker.sendCount==3);cases++;
   reset10();start10();broker.fill=2;submit10("-1|20042|20062|20016|20010|19999","US500.F");
   assert(broker.sendCount==3 && broker.legs[0].type==ORDER_TYPE_SELL && broker.legs[2].sl==20062.5 &&
          broker.legs[2].type_filling==ORDER_FILLING_IOC);cases++;
   for(int j=0;j<7;j++){
      reset10();
      switch(j){
         case 0:broker.mode=0;break; case 1:broker.server="MetaQuotes-Demo";break;
         case 2:broker.hedge=0;break;case 3:broker.currency="GBP";break;
         case 4:ExpectedDemoLogin=0;break; case 5:broker.online=false;break;
         case 6:RiskPercent=1;break;
      }
      assert(OnInit()==INIT_FAILED);cases++;
   }
   for(int j=0;j<26;j++){
      reset10();start10();
      switch(j){
         case 0:broker.trade=false;break;case 1:broker.history=false;break;
         case 2:broker.mode=0;break;case 3:broker.manual=1;break;
         case 4:broker.pending=1;break;case 5:broker.login++;break;
         case 6:broker.sync=false;break;case 7:broker.check=false;break;
         case 8:broker.flags=1;break;case 9:broker.free=1;break;
         case 10:broker.loss=90;broker.fees=11;break;case 11:broker.tick=BASE-2;break;
         case 12:broker.t=BASE+16;broker.tick=broker.t;break;
         case 13:broker.offset=7200;break;case 14:broker.close=20043;break;
         case 15:broker.ask=20055;break;case 16:broker.stops=5000;break;
         case 17:broker.min=1;break;case 18:broker.brokenFile=true;break;
         case 19:broker.ticksize=0;break;case 20:broker.disableAt=3;break;
         case 21:broker.fill=0;break;case 22:broker.calc=false;break;
         case 23:broker.equity=0;break;case 24:broker.stop=true;break;
         case 25:broker.files[HALT10]="uncertain";break;
      }
      submit10();assert(broker.sendCount==0);cases++;
   }
   for(int i=0;i<7;i++){
      reset10();start10();
      switch(i){
         case 0:broker.failAt=1;break;case 1:broker.failAt=2;break;
         case 2:broker.partialAt=1;break;case 3:broker.invalidResponse=true;break;
         case 4:broker.missingSL=1;break;case 5:broker.switched=1;break;case 6:broker.slip=2;break;
      }
      submit10();int before=broker.sendCount;
      assert(before==(i==1?2:1) && blocked10 && FileIsExist(HALT10,FILE_COMMON));
      advance10();submit10();assert(broker.sendCount==before);
      OnDeinit(0);broker.login=777;assert(OnInit()==INIT_FAILED);cases++;
   }
   for(string levels:{"0|20042|20018|20064|20078|0","1|20042|20018|20045|20047|0",
                      "1|20042|20018|20064|20064|0","1|20042|20018|20064|20078|nan",
                      "1|20042|20018|20064|20078|0|extra","1|20042|20044|20064|20078|0",
                      "1|20042|20018|20064|0|0","1|20042|20018|20064.01|20078|0"}){
       reset10();start10();submit10(levels);assert(!broker.sendCount);cases++;
   }
   reset10();start10();broker.loss=93;submit10();
   assert(broker.sendCount==2 && (broker.legs[0].volume+broker.legs[1].volume)*26.25<=7.000001);cases++;
   reset10();start10();broker.files[DIR10+"US100.F.txt"]="ICT10|old|DEMO|"+host;OnTimer();assert(!broker.sendCount);cases++;
   assert(Window10(2026,3,6,5,14,31) && !Window10(2026,3,6,5,13,31));
   assert(Window10(2026,3,9,1,13,31) && !Window10(2026,3,9,1,13,30));
   assert(!Window10(2026,11,2,1,13,31) && Window10(2026,11,2,1,14,31));
   assert(!Window10(2026,10,11,0,14,31));cases++;
   int loops=0;
   for(int k=1;k<=500;k++) for(int n=1;n<=12;n++)for(int j=2;j<=3;j++){
      Book10 b={}; Config10(b); b.balance=b.equity=b.opening=10000;
      Contract10 c={};c.minLot=n*.01;c.step=.01;c.maxLot=5;
      Plan10 p={};p.count=j;
      bool pass=Allocate10(b,c,k,p);
      if(pass){
         double amount=0;
         for(int t=0;t<p.count;t++){assert(p.vol[t]+1e-9>=c.minLot && OnGrid10(p.vol[t],c.step));amount+=p.vol[t];}
         assert(amount*k<=25.0000001 && amount<=1.0000001 && p.count>=2 && p.count<=j);
      } else assert(2*c.minLot*k>25-1e-8);
      loops++;
   }
   std::cout<<cases<<" offline EA scenarios passed and "<<loops<<" volume checks passed. No MT5 connection.\n";
}
