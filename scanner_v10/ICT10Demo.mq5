#property strict
#property version "10.00"
#property description "HFM demo only. Attach one instance to US100.F M1. Preview is the default."
#include "ICT10Rules.mqh"

input bool EnableDemoOrders=false;   // Allow demo orders with dated Python authorization
input long ExpectedDemoLogin=0;      // Demo account number entered locally for armed mode only
input double RiskPercent=0.25;       // Per setup, all legs together, maximum 0.50
input double DailyLossPercent=1.0;    // New-entry cutoff, maximum 2.00
input int MaxSetups=2;               // Reserved attempts per broker day across both symbols
input double MaxTotalLots=1.0;       // Combined volume ceiling, maximum 5
input double CostPerLot=2.50;        // Estimated USD round trip per lot. Verify with broker.

const string SERVER10="HFMarketsGlobal-Demo";
const string DIR10="ICT10\\";
const string HALT10="ICT10\\REVIEW_REQUIRED.txt";
const long MAGIC10=102022100;
long boundLogin=0;
int instanceLock=INVALID_HANDLE;
string sessionKey,mode10;
string seen10[2];
bool blocked10=false;
datetime connectedAt=0;
datetime lastProbe10=0;

void Report10(string symbol,string text) {
   string line=TimeToString(TimeGMT(),TIME_DATE|TIME_SECONDS)+" UTC | "+mode10+" | "+symbol+" | "+text;
   Print("ICT10 ",line);
   int h=FileOpen(DIR10+"journal.txt",FILE_READ|FILE_WRITE|FILE_COMMON|FILE_TXT|FILE_ANSI|FILE_SHARE_READ);
   if(h!=INVALID_HANDLE) {
      FileSeek(h,0,SEEK_END);
      FileWriteString(h,line+"\r\n");
      FileClose(h);
   }
}
bool Save10(string file,string line) {
   string temp=file+"."+sessionKey+".tmp";
   int h=FileOpen(temp,FILE_WRITE|FILE_COMMON|FILE_ANSI|FILE_TXT);
   if(h==INVALID_HANDLE) return false;
   uint n=FileWriteString(h,line);
   FileFlush(h);
   FileClose(h);
   if(n!=(uint)StringLen(line)) return false;
   return FileMove(temp,FILE_COMMON,file,FILE_COMMON|FILE_REWRITE);
}
bool Identity10() {
   return Account10(AccountInfoInteger(ACCOUNT_TRADE_MODE)==ACCOUNT_TRADE_MODE_DEMO,
                    AccountInfoInteger(ACCOUNT_MARGIN_MODE)==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING,
                    AccountInfoString(ACCOUNT_CURRENCY)=="USD",
                    AccountInfoString(ACCOUNT_SERVER)==SERVER10,
                    boundLogin>0 && boundLogin==AccountInfoInteger(ACCOUNT_LOGIN) &&
                    (!EnableDemoOrders || (ExpectedDemoLogin>0 && boundLogin==ExpectedDemoLogin)),
                    (bool)TerminalInfoInteger(TERMINAL_CONNECTED));
}
bool Permissions10(const Signal10 &s) {
   return Identity10() && !blocked10 && !IsStopped() &&
          Ready10(s.mode=="DEMO",EnableDemoOrders,(bool)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED),
             (bool)MQLInfoInteger(MQL_TRADE_ALLOWED),(bool)AccountInfoInteger(ACCOUNT_TRADE_ALLOWED),
             (bool)AccountInfoInteger(ACCOUNT_TRADE_EXPERT));
}
void Config10(Book10 &b) {
   b.riskPct=RiskPercent;
   b.dailyPct=DailyLossPercent;
   b.maxAttempts=MaxSetups;
   b.lotCap=MaxTotalLots;
   b.commission=CostPerLot;
}
bool PriceText10(string text) {
   int n=StringLen(text);
   if(n<1 || n>17 || StringFind(text,".")==0 || StringSubstr(text,n-1)==".") return false;
   int dot=-1;
   for(int j=0;j<n;j++) {
      ushort ch=StringGetCharacter(text,j);
      if(ch=='.' && dot<0) dot=j;
      else if(ch<'0' || ch>'9') return false;
   }
   return (dot<0 || n-dot<=9) && StringToDouble(text)<10000000;
}
bool Parse10(string line,string symbol,Signal10 &s) {
   string a[];
   if(StringSplit(line,'|',a)!=14 || a[0]!="ICT10" || a[1]!=sessionKey || a[2]!=mode10 ||
      a[3]!=SERVER10 || a[4]!=symbol || (symbol!="US100.F" && symbol!="US500.F") ||
      (a[6]!="7200" && a[6]!="10800") || (a[7]!="1" && a[7]!="-1") || a[13]!="END") return false;
   s.closeTime=StringToInteger(a[5]);
   if(IntegerToString(s.closeTime)!=a[5] || StringLen(a[5])!=10 || s.closeTime<=(long)connectedAt) return false;
   for(int i=8;i<13;i++) if(!PriceText10(a[i])) return false;
   s.symbol=symbol; s.mode=a[2]; s.side=(int)StringToInteger(a[7]); s.offset=(int)StringToInteger(a[6]);
   s.reference=StringToDouble(a[8]); s.anchor=StringToDouble(a[9]);
   for(int i=0;i<3;i++) s.target[i]=StringToDouble(a[10+i]);
   MqlDateTime stamp={};
   return TimeToStruct((datetime)s.closeTime,stamp) &&
          Window10(stamp.year,stamp.mon,stamp.day,stamp.day_of_week,stamp.hour,stamp.min);
}
bool Quote10(const Signal10 &s,MqlTick &q) {
   if(!Identity10() || !SymbolIsSynchronized(s.symbol) || !SymbolInfoTick(s.symbol,q) ||
      !Timely10((long)TimeGMT(),s.closeTime,(long)q.time-s.offset,s.offset) ||
      !Positive10(q.bid) || !Positive10(q.ask) || q.ask<q.bid) return false;
   MqlRates rates[];
   if(CopyRates(s.symbol,PERIOD_M1,0,2,rates)!=2 ||
      (long)rates[1].time!=s.closeTime+s.offset || rates[0].time+60!=rates[1].time ||
      MathAbs(rates[0].close-s.reference)>1e-8) return false;
   // Reject crossed stops/targets even if the first few ticks subsequently reversed.
   if(s.side==1 && (rates[1].low<s.anchor || rates[1].high>=s.target[0])) return false;
   if(s.side==-1 && (rates[1].high>s.anchor || rates[1].low<=s.target[0])) return false;
   return true;
}
bool ContractInfo10(string name,const MqlTick &q,Contract10 &c) {
   long flags=0,stops=0,freeze=0;
   double point=0;
   c.bid=q.bid; c.ask=q.ask;
   if(SymbolInfoInteger(name,SYMBOL_TRADE_MODE)!=SYMBOL_TRADE_MODE_FULL ||
      !SymbolInfoInteger(name,SYMBOL_ORDER_MODE,flags) ||
      (flags&SYMBOL_ORDER_MARKET)==0 || (flags&SYMBOL_ORDER_SL)==0 || (flags&SYMBOL_ORDER_TP)==0 ||
      !SymbolInfoInteger(name,SYMBOL_TRADE_STOPS_LEVEL,stops) ||
      !SymbolInfoInteger(name,SYMBOL_TRADE_FREEZE_LEVEL,freeze) ||
      !SymbolInfoDouble(name,SYMBOL_POINT,point) || !Positive10(point) ||
      !SymbolInfoDouble(name,SYMBOL_TRADE_TICK_SIZE,c.tick) || !Positive10(c.tick) ||
      !SymbolInfoDouble(name,SYMBOL_VOLUME_MIN,c.minLot) || !Positive10(c.minLot) ||
      !SymbolInfoDouble(name,SYMBOL_VOLUME_STEP,c.step) || !Positive10(c.step) ||
      !SymbolInfoDouble(name,SYMBOL_VOLUME_MAX,c.maxLot) || !Positive10(c.maxLot)) return false;
   c.minDistance=MathMax(stops,freeze)*point+c.tick;
   return true;
}
void Probe10(string name) {
   // Report live contract data without constructing a trade request.
   MqlTick q={}; Contract10 c={};
   string status="waiting for symbol or contract";
   if(SymbolIsSynchronized(name) && SymbolInfoTick(name,q) && q.ask>=q.bid && q.bid>0 &&
      ContractInfo10(name,q,c)) {
      double loss=0;
      status="profit calculation unavailable";
      if(OrderCalcProfit(ORDER_TYPE_BUY,name,c.minLot,q.ask,q.ask-100*c.tick,loss) && loss<0) {
         status=StringFormat("min %.8f | step %.8f | tick %.8f | spread %.8f | 100-tick loss at min lot USD %.4f",
                             c.minLot,c.step,c.tick,q.ask-q.bid,-loss);
      }
   }
   Save10(DIR10+name+".contract",sessionKey+"|"+IntegerToString((long)TimeGMT())+"|"+status);
}
string Day10(const Signal10 &s) {
   return DIR10+"day-"+IntegerToString((s.closeTime+s.offset)/86400)+"-";
}
string Slot10(const Signal10 &s,int i) {return Day10(s)+IntegerToString(i)+".lock";}
int Attempts10(const Signal10 &s) {
   int used=0;
   for(int k=0;k<4;k++) if(FileIsExist(Slot10(s,k),FILE_COMMON)) used++;
   return used;
}
bool Already10(const Signal10 &s) {
   // One attempt for a given M1 close across both indices, including after a restart.
   for(int k=0;k<4;k++) {
      string file=Slot10(s,k);
      if(!FileIsExist(file,FILE_COMMON)) continue;
      int h=FileOpen(file,FILE_READ|FILE_COMMON|FILE_TXT|FILE_ANSI);
      if(h==INVALID_HANDLE) return true;
      string value=FileReadString(h);
      FileClose(h);
      long stamp=StringToInteger(value);
      if(stamp<=0 || stamp>=s.closeTime || IntegerToString(stamp)!=value) return true;
   }
   return false;
}
bool BudgetInfo10(const Signal10 &s,Book10 &b) {
   Config10(b);
   b.attempts=Attempts10(s);
   b.equity=AccountInfoDouble(ACCOUNT_EQUITY);
   b.balance=AccountInfoDouble(ACCOUNT_BALANCE);
   b.losses=0;
   datetime midnight=(datetime)(((s.closeTime+s.offset)/86400)*86400);
   if(!HistorySelect(midnight,midnight+86399)) return false;
   double net=0;
   for(int k=0;k<HistoryDealsTotal();k++) {
      ulong ticket=HistoryDealGetTicket(k);
      double pl=0,fee=0,swap=0,commission=0;
      long kind=0;
      if(!ticket || !HistoryDealGetInteger(ticket,DEAL_TYPE,kind) ||
         !HistoryDealGetDouble(ticket,DEAL_PROFIT,pl) ||
         !HistoryDealGetDouble(ticket,DEAL_SWAP,swap) ||
         !HistoryDealGetDouble(ticket,DEAL_FEE,fee) ||
         !HistoryDealGetDouble(ticket,DEAL_COMMISSION,commission)) return false;
      // Cash movements do not refill the day's allowance. Do not give profits back as new risk.
      if(kind==DEAL_TYPE_BALANCE || kind==DEAL_TYPE_CREDIT) continue;
      b.losses+=MathMax(0.0,-pl)+MathMax(0.0,-fee)+MathMax(0.0,-swap)+MathMax(0.0,-commission);
      net+=pl+fee+swap+commission;
   }
   b.opening=b.balance-net;
   return MathIsValidNumber(net) && MathIsValidNumber(b.losses) && Budget10(b)>0;
}
bool PlanOrder10(const Signal10 &s,const Contract10 &c,const Book10 &b,Plan10 &p) {
   if(!Prices10(s,c,p)) return false;
   ENUM_ORDER_TYPE type=(s.side==1 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   double loss=0;
   if(!OrderCalcProfit(type,s.symbol,c.minLot,p.worst,p.lossExit,loss) || loss>=0 ||
      !Allocate10(b,c,-loss/c.minLot+b.commission,p)) return false;
   double reward=0,required=0,risk=0;
   for(int i=0;i<p.count;i++) {
      double actualLoss=0,gain=0,margin=0;
      if(!OrderCalcProfit(type,s.symbol,p.vol[i],p.worst,p.lossExit,actualLoss) || actualLoss>=0 ||
         !OrderCalcProfit(type,s.symbol,p.vol[i],p.worst,s.target[i],gain) ||
         !OrderCalcMargin(type,s.symbol,p.vol[i],p.worst,margin) || !Positive10(margin) ||
         gain<=p.vol[i]*b.commission) return false;
      reward+=gain-p.vol[i]*b.commission;
      risk+=-actualLoss+p.vol[i]*b.commission;
      required+=margin;
   }
   p.risk=MathMax(risk,p.risk);
   return Positive10(p.risk) && p.risk<=p.budget+1e-8 && reward>=p.risk &&
          required<=0.8*AccountInfoDouble(ACCOUNT_MARGIN_FREE);
}
bool Request10(const Signal10 &s,const Contract10 &c,const Plan10 &p,int i,MqlTradeRequest &req) {
   long fill=0;
   if(!SymbolInfoInteger(s.symbol,SYMBOL_FILLING_MODE,fill)) return false;
   if((fill&SYMBOL_FILLING_FOK)!=0) req.type_filling=ORDER_FILLING_FOK;
   else if((fill&SYMBOL_FILLING_IOC)!=0) req.type_filling=ORDER_FILLING_IOC;
   else {
      long exec=SymbolInfoInteger(s.symbol,SYMBOL_TRADE_EXEMODE);
      if(exec!=SYMBOL_TRADE_EXECUTION_INSTANT && exec!=SYMBOL_TRADE_EXECUTION_REQUEST) return false;
      req.type_filling=ORDER_FILLING_FOK;
   }
   req.type=(s.side==1 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   req.action=TRADE_ACTION_DEAL;
   req.symbol=s.symbol;
   req.magic=MAGIC10;
   req.volume=p.vol[i];
   req.price=p.entry;
   req.deviation=(ulong)MathFloor(2*c.tick/SymbolInfoDouble(s.symbol,SYMBOL_POINT));
   req.sl=NormalizeDouble(p.stop,(int)SymbolInfoInteger(s.symbol,SYMBOL_DIGITS));
   req.tp=s.target[i];
   req.comment="ICT10-"+IntegerToString(s.closeTime)+"-"+IntegerToString(i+1);
   return req.sl>0 && req.tp>0 && MathAbs(req.sl-p.stop)<1e-8;
}
bool Check10(MqlTradeRequest &request) {
   MqlTradeCheckResult check={};
   return OrderCheck(request,check) && (check.retcode==0 || check.retcode==TRADE_RETCODE_DONE)
          && check.margin_free>0;
}
bool Protected10(ulong ticket,const MqlTradeRequest &req) {
   return ticket>0 && PositionSelectByTicket(ticket) &&
          PositionGetInteger(POSITION_MAGIC)==MAGIC10 && PositionGetString(POSITION_SYMBOL)==req.symbol &&
          PositionGetInteger(POSITION_TYPE)==(req.type==ORDER_TYPE_BUY ? POSITION_TYPE_BUY : POSITION_TYPE_SELL) &&
          MathAbs(PositionGetDouble(POSITION_SL)-req.sl)<1e-8 &&
          MathAbs(PositionGetDouble(POSITION_TP)-req.tp)<1e-8 &&
          MathAbs(PositionGetDouble(POSITION_VOLUME)-req.volume)<1e-9;
}
bool Reserve10(const Signal10 &s,int expected) {
   if(!Permissions10(s) || FileIsExist(HALT10,FILE_COMMON) || Already10(s) ||
      expected!=Attempts10(s) || expected>=MaxSetups || FileIsExist(Slot10(s,expected),FILE_COMMON)) return false;
   // Persist before the first submission. Crash, partial or unknown outcome leaves a manual-review latch.
   if(!Save10(HALT10,s.symbol+" "+IntegerToString(s.closeTime)+" - reconcile open legs in MT5")) return false;
   if(!Save10(Slot10(s,expected),IntegerToString(s.closeTime))) return false;
   return FileIsExist(HALT10,FILE_COMMON) && Attempts10(s)==expected+1;
}
bool Execute10(const Signal10 &s,const Contract10 &c,const Book10 &b,const Plan10 &p) {
   MqlTradeRequest req[3];
   ulong tickets[3]={};
   for(int i=0;i<p.count;i++) {
      ZeroMemory(req[i]);
      if(!Request10(s,c,p,i,req[i]) || !Check10(req[i])) {
         Report10(s.symbol,"SKIP | preflight failed for leg "+IntegerToString(i+1));
         return false;
      }
   }
   if(!Reserve10(s,b.attempts)) {Report10(s.symbol,"SKIP | reservation failed");return false;}
   for(int i=0;i<p.count;i++) {
      MqlTick q={};
      bool ok=Permissions10(s) && Quote10(s,q) && OrdersTotal()==0 && PositionsTotal()==i;
      for(int j=0;j<i && ok;j++) ok=Protected10(tickets[j],req[j]);
      double price=(s.side==1 ? q.ask : q.bid);
      double remain=(price-p.stop)*s.side;
      double minDistance=c.minDistance;
      if(!ok || MathAbs(price-p.entry)>2*c.tick+1e-8 || !Positive10(remain) ||
         (q.ask-q.bid)>0.25*remain || ((s.side==1 ? q.bid : q.ask)-p.stop)*s.side<minDistance ||
         (s.target[i]-price)*s.side<minDistance || !Check10(req[i]) || !Permissions10(s) ||
         (long)TimeGMT()>s.closeTime+15 || OrdersTotal()!=0 || PositionsTotal()!=i) return false;
      MqlTradeResult result={};
      bool submitted=OrderSend(req[i],result);
      tickets[i]=result.order;
      bool good=Confirm10(submitted,result.retcode==TRADE_RETCODE_DONE && result.retcode_external==0,
                          result.deal>0 && result.order>0,Protected10(tickets[i],req[i]),
                          req[i].volume,result.volume,result.price,p.worst,s.side);
      Report10(s.symbol,StringFormat("leg %d | code %u | volume %.8f | fill %.8f | %s",
               i+1,result.retcode,result.volume,result.price,(good ? "confirmed" : "REVIEW")));
      if(!good) return false;
   }
   return FileDelete(HALT10,FILE_COMMON);
}
void Process10(const Signal10 &s) {
   MqlTick q={}; Contract10 c={}; Book10 b={}; Plan10 p={};
   if(!Quote10(s,q)) {Report10(s.symbol,"SKIP | expired, crossed or mismatched candle");return;}
   if(PositionsTotal()!=0 || OrdersTotal()!=0 || Already10(s)) {
      Report10(s.symbol,"SKIP | existing exposure, duplicate or locked ledger"); return;
   }
   if(!BudgetInfo10(s,b)) {Report10(s.symbol,"SKIP | history or daily limit");return;}
   if(!ContractInfo10(s.symbol,q,c) || !PlanOrder10(s,c,b,p)) {
      Report10(s.symbol,"SKIP | contract, price, margin, size or reward below 1R");return;
   }
   Report10(s.symbol,StringFormat("%s | %d legs | %.8f lots | modeled risk %.2f USD | stop %.8f",
              (s.side==1 ? "BUY" : "SELL"),p.count,p.lots,p.risk,p.stop));
   for(int j=0;j<p.count;j++) Report10(s.symbol,StringFormat("TP%d %.8f | %.8f lots",j+1,s.target[j],p.vol[j]));
   if(s.mode=="PREVIEW" || !EnableDemoOrders) {Report10(s.symbol,"Preview only");return;}
   if(!Permissions10(s)) {Report10(s.symbol,"SKIP | permissions unavailable");return;}
   if(!Execute10(s,c,b,p) && FileIsExist(HALT10,FILE_COMMON)) {
      blocked10=true;
      Report10(s.symbol,"HALTED | inspect MT5 positions and history before clearing REVIEW_REQUIRED.txt");
      Alert("ICT10 demo stopped. Check fills, stop-loss and take-profit on ",s.symbol," in MT5.");
   }
}
void Read10(int index,string symbol) {
   string path=DIR10+symbol+".txt";
   if(!FileIsExist(path,FILE_COMMON)) return;
   int h=FileOpen(path,FILE_COMMON|FILE_READ|FILE_TXT|FILE_ANSI);
   if(h==INVALID_HANDLE) return;
   string line="";
   if(FileSize(h)<512) line=FileReadString(h);
   bool eof=FileIsEnding(h);
   FileClose(h);
   if(!eof || line=="" || line==seen10[index]) return;
   seen10[index]=line;
   Signal10 s={};
   if(Parse10(line,symbol,s)) Process10(s);
}
int OnInit() {
   Book10 b={};
   Config10(b);
   boundLogin=AccountInfoInteger(ACCOUNT_LOGIN);
   mode10=EnableDemoOrders ? "DEMO" : "PREVIEW";
   if(_Symbol!="US100.F" || _Period!=PERIOD_M1 || !Identity10() ||
      MQLInfoInteger(MQL_TESTER) || !Limits10(b)) {
      Print("ICT10 blocked. Use one US100.F M1 chart on HFM USD hedging demo. Check inputs and demo login.");
      return INIT_FAILED;
   }
   instanceLock=FileOpen(DIR10+"single.lock",FILE_WRITE|FILE_BIN|FILE_COMMON);
   if(instanceLock==INVALID_HANDLE) {Print("ICT10 cannot acquire exclusive file. Check duplicate EAs.");return INIT_FAILED;}
   if(FileIsExist(HALT10,FILE_COMMON)) {Print("ICT10 requires manual review. Inspect positions and history.");return INIT_FAILED;}
   connectedAt=TimeGMT();
   sessionKey=IntegerToString((long)connectedAt)+IntegerToString((long)GetTickCount64());
   lastProbe10=0;
   if(!EventSetTimer(1)) return INIT_FAILED;
   Report10(_Symbol,"Started | US100.F + US500.F | one EA for both");
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason) {
   EventKillTimer();
   if(instanceLock!=INVALID_HANDLE) {
      if(sessionKey!="" && FileIsExist(DIR10+"ready.txt",FILE_COMMON)) FileDelete(DIR10+"ready.txt",FILE_COMMON);
      FileClose(instanceLock);
      instanceLock=INVALID_HANDLE;
   }
}
void OnTimer() {
   if(blocked10 || !Identity10() || FileIsExist(HALT10,FILE_COMMON)) return;
   Signal10 gate={}; gate.mode=mode10;
   if(EnableDemoOrders && !Permissions10(gate)) return;
   if(TimeGMT()-lastProbe10>=15) {
      Probe10("US100.F");
      Probe10("US500.F");
      lastProbe10=TimeGMT();
   }
   string heartbeat="ICT10|"+SERVER10+"|"+mode10+"|"+sessionKey+"|"+IntegerToString((long)TimeGMT());
   if(!Save10(DIR10+"ready.txt",heartbeat)) return;
   Read10(0,"US100.F");
   if(!blocked10 && !FileIsExist(HALT10,FILE_COMMON)) Read10(1,"US500.F");
}
