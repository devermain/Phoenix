// Minimal in-memory broker for testing the EA logic. No terminal, network or filesystem I/O.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdlib>
#include <cstdio>
#include <ctime>
#include <cstring>
#include <map>
#include <string>
#include <vector>
#include <iostream>
#include <limits>
using std::string;
using ulong=unsigned long long;
using ushort=unsigned short;
using uint=unsigned int;
using datetime=long;
using ENUM_ORDER_TYPE=int;
#define input
#define ZeroMemory(x) x={}
enum {ACCOUNT_LOGIN=1,ACCOUNT_TRADE_MODE,ACCOUNT_TRADE_MODE_DEMO,ACCOUNT_MARGIN_MODE,
   ACCOUNT_MARGIN_MODE_RETAIL_HEDGING,ACCOUNT_CURRENCY,ACCOUNT_SERVER,TERMINAL_CONNECTED,
   TERMINAL_TRADE_ALLOWED,MQL_TRADE_ALLOWED,ACCOUNT_TRADE_ALLOWED,ACCOUNT_TRADE_EXPERT,
   ACCOUNT_EQUITY,ACCOUNT_BALANCE,ACCOUNT_MARGIN_FREE,MQL_TESTER,PERIOD_M1,SYMBOL_TRADE_MODE,
   SYMBOL_TRADE_MODE_FULL,SYMBOL_ORDER_MODE,SYMBOL_TRADE_STOPS_LEVEL,SYMBOL_TRADE_FREEZE_LEVEL,
   SYMBOL_POINT,SYMBOL_TRADE_TICK_SIZE,SYMBOL_VOLUME_MIN,SYMBOL_VOLUME_STEP,SYMBOL_VOLUME_MAX,
   DEAL_TYPE,DEAL_TYPE_BALANCE,DEAL_TYPE_CREDIT,DEAL_PROFIT,DEAL_FEE,DEAL_SWAP,DEAL_COMMISSION,
   ORDER_TYPE_BUY,ORDER_TYPE_SELL,SYMBOL_FILLING_MODE,ORDER_FILLING_FOK,ORDER_FILLING_IOC,
   SYMBOL_TRADE_EXEMODE,SYMBOL_TRADE_EXECUTION_INSTANT,SYMBOL_TRADE_EXECUTION_REQUEST,
   TRADE_ACTION_DEAL,SYMBOL_DIGITS,TRADE_RETCODE_DONE,POSITION_MAGIC,POSITION_SYMBOL,
   POSITION_TYPE,POSITION_TYPE_BUY,POSITION_TYPE_SELL,POSITION_SL,POSITION_TP,POSITION_VOLUME};
enum {FILE_COMMON=1,FILE_ANSI=2,FILE_TXT=4,FILE_BIN=8,FILE_READ=16,FILE_WRITE=32,
   FILE_SHARE_READ=64,FILE_REWRITE=128,INVALID_HANDLE=-1,SEEK_END_STUB=0,
   INIT_SUCCEEDED=0,INIT_FAILED=1,TIME_DATE=1,TIME_SECONDS=2,SYMBOL_ORDER_MARKET=1,
   SYMBOL_ORDER_SL=2,SYMBOL_ORDER_TP=4,SYMBOL_FILLING_FOK=1,SYMBOL_FILLING_IOC=2};
struct MqlTick {double bid,ask; long time;};
struct MqlRates {long time; double close,low,high;};
struct MqlDateTime {int year,mon,day,day_of_week,hour,min;};
struct MqlTradeRequest {
   int type_filling,type,action;
   string symbol,comment;
   long magic;
   double volume,price,sl,tp;
   ulong deviation;
};
struct MqlTradeResult {int retcode,retcode_external;ulong order,deal;double volume,price;};
struct MqlTradeCheckResult {double margin_free;int retcode;};
constexpr long BASE=1791898500;
const string host="HFMarketsGlobal-Demo";
struct Fake {
   string server=host,currency="USD",symbol="US100.F";
   long login=777,mode=ACCOUNT_TRADE_MODE_DEMO,hedge=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING;
   bool online=true,history=true,trade=true,check=true,sync=true,blocked=false,
        brokenFile=false,wrongAccount=false,calc=true,stop=false,invalidResponse=false;
   long t=BASE+2,bar=BASE,tick=BASE+2,offset=10800;
   double bid=20042,ask=20042.5,close=20042,ticksize=.25,min=.01,step=.01,maximum=5,
          balance=10000,equity=10000,free=10000,loss=0,fees=0,rate=1;
   int sendCount=0,checkCount=0,failAt=0,partialAt=0,missingSL=0,manual=0,pending=0,
       slip=0,switched=0,fill=1,flags=7,stops=0,selected=-1,disableAt=0;
   std::vector<MqlTradeRequest> legs;
   std::map<string,string> files;
   std::map<int,string> fd;
   int next=1;
} broker;
const string _Symbol="US100.F";
const int _Period=PERIOD_M1;
double MathMin(double a,double b){return std::min(a,b);}
double MathMax(double a,double b){return std::max(a,b);}
double MathRound(double v){return std::round(v);}
double MathFloor(double v){return std::floor(v);}
double MathAbs(double v){return std::abs(v);}
bool MathIsValidNumber(double v){return std::isfinite(v);}
double NormalizeDouble(double v,int n){double a=std::pow(10.,n);return std::round(a*v)/a;}
int StringLen(const string& s){return int(s.size());}
long StringToInteger(const string& s){return std::strtol(s.c_str(),nullptr,10);}
double StringToDouble(const string& s){return std::strtod(s.c_str(),nullptr);}
ushort StringGetCharacter(const string& s,int i){return s.at(i);}
int StringFind(const string& s,const string& sub){return static_cast<int>(s.find(sub));}
string StringSubstr(const string& s,int i){return s.substr(i);}
int StringSplit(const string& s,char c,std::vector<string>& out){
   size_t start=0,pos;
   while((pos=s.find(c,start))!=string::npos){out.push_back(s.substr(start,pos-start));start=pos+1;}
   out.push_back(s.substr(start));return int(out.size());
}
string IntegerToString(long i){return std::to_string(i);}
template<typename... Args> string StringFormat(string fmt,Args...){return fmt;}
template<typename... Args> void Print(Args...){}
template<typename... Args> void Alert(Args...){}
long TimeGMT(){return broker.t;}
bool TimeToStruct(long t,MqlDateTime &a){
   auto tt=static_cast<time_t>(t);auto b=std::gmtime(&tt);
   if(!b) return false;
   a={b->tm_year+1900,b->tm_mon+1,b->tm_mday,b->tm_wday,b->tm_hour,b->tm_min};return true;
}
string TimeToString(long t,int){return IntegerToString(t);}
bool SymbolIsSynchronized(string){return broker.sync;}
bool SymbolInfoTick(string,MqlTick &q){q={broker.bid,broker.ask,broker.tick+broker.offset};return true;}
int CopyRates(string,int,int,int,MqlRates* r){
    r[0]={broker.bar+broker.offset-60,broker.close,broker.close-1,broker.close+1};
    r[1]={broker.bar+broker.offset,broker.bid,broker.bid,broker.ask};return 2;
}
long AccountInfoInteger(int k){
   switch(k){
    case ACCOUNT_TRADE_MODE:return broker.mode;
    case ACCOUNT_LOGIN:return broker.login;
    case ACCOUNT_MARGIN_MODE:return broker.hedge;
    case ACCOUNT_TRADE_ALLOWED:case ACCOUNT_TRADE_EXPERT:return broker.trade;
   }return 0;
}
string AccountInfoString(int k){return k==ACCOUNT_SERVER?broker.server:broker.currency;}
double AccountInfoDouble(int k){return k==ACCOUNT_MARGIN_FREE?broker.free:(k==ACCOUNT_EQUITY?broker.equity:broker.balance);}
long TerminalInfoInteger(int k){return k==TERMINAL_CONNECTED?broker.online:broker.trade;}
long MQLInfoInteger(int k){return k==MQL_TESTER?false:broker.trade;}
bool IsStopped(){return broker.stop;}
long SymbolInfoInteger(string,int k){
    switch(k){
      case SYMBOL_TRADE_MODE:return SYMBOL_TRADE_MODE_FULL;
      case SYMBOL_ORDER_MODE:return broker.flags;
      case SYMBOL_TRADE_STOPS_LEVEL:return broker.stops;
      case SYMBOL_FILLING_MODE:return broker.fill;
      case SYMBOL_DIGITS:return 2;
    }return 0;
}
bool SymbolInfoInteger(string s,int k,long &v){v=SymbolInfoInteger(s,k);return true;}
double SymbolInfoDouble(string,int k){
   switch(k){
    case SYMBOL_POINT:return .01;
    case SYMBOL_TRADE_TICK_SIZE:return broker.ticksize;
    case SYMBOL_VOLUME_MIN:return broker.min;
    case SYMBOL_VOLUME_MAX:return broker.maximum;
    case SYMBOL_VOLUME_STEP:return broker.step;
   }return 0;
}
bool SymbolInfoDouble(string s,int k,double &v){v=SymbolInfoDouble(s,k);return true;}
bool HistorySelect(long,long){return broker.history;}
int HistoryDealsTotal(){return 1;}
ulong HistoryDealGetTicket(int){return 1;}
bool HistoryDealGetInteger(ulong,int,long &value){value=10000;return true;}
bool HistoryDealGetDouble(ulong,int key,double &value){
    value=key==DEAL_PROFIT?-broker.loss:(key==DEAL_COMMISSION?-broker.fees:0);return true;
}
bool OrderCalcProfit(int type,string,double lots,double from,double to,double &p){
    p=(type==ORDER_TYPE_BUY?1:-1)*(to-from)*lots*broker.rate;return broker.calc;
}
bool OrderCalcMargin(int,string,double lots,double,double &out){out=lots*500;return true;}
bool OrderCheck(MqlTradeRequest &r,MqlTradeCheckResult &chk){
    broker.checkCount++;
    if(broker.disableAt==broker.checkCount)broker.trade=false;
    chk.margin_free=broker.free-r.volume*500;
    return broker.check;
}
int PositionsTotal(){return int(broker.legs.size())+broker.manual;}
int OrdersTotal(){return broker.pending;}
bool OrderSend(MqlTradeRequest &r,MqlTradeResult &out){
    assert(broker.mode==ACCOUNT_TRADE_MODE_DEMO && broker.server==host && broker.trade && broker.online);
    assert(r.sl>0 && r.tp>0 && r.volume>=broker.min && r.action==TRADE_ACTION_DEAL);
    assert(broker.files.count("ICT10\\REVIEW_REQUIRED.txt"));
    int i=++broker.sendCount;
    if(i==broker.failAt)return false;
    broker.legs.push_back(r);
    if(i==broker.missingSL)broker.legs.back().sl=0;
    if(i==broker.switched)broker.login++;
    out.order=broker.legs.size();out.deal=out.order;
    out.retcode=broker.invalidResponse?10008:TRADE_RETCODE_DONE;
    out.volume=(i==broker.partialAt?.5:1)*r.volume;
    out.price=r.price+(r.type==ORDER_TYPE_BUY?1:-1)*broker.slip;
    return true;
}
bool PositionSelectByTicket(ulong ticket){
    broker.selected=int(ticket)-1;return ticket>=1 && ticket<=broker.legs.size();
}
long PositionGetInteger(int k){
    auto pos=broker.legs.at(broker.selected);
    return k==POSITION_MAGIC?pos.magic:(pos.type==ORDER_TYPE_BUY?POSITION_TYPE_BUY:POSITION_TYPE_SELL);
}
string PositionGetString(int){return broker.legs.at(broker.selected).symbol;}
double PositionGetDouble(int k){
    auto p=broker.legs.at(broker.selected);
    return k==POSITION_SL?p.sl:k==POSITION_TP?p.tp:p.volume;
}
int FileOpen(string f,int flags){
    if((flags&FILE_READ) && !(flags&FILE_WRITE) && !broker.files.count(f))return INVALID_HANDLE;
    if(!(flags&FILE_READ))broker.files[f].clear();
    int h=broker.next++;broker.fd[h]=f;return h;
}
void FileClose(int h){broker.fd.erase(h);}
void FileFlush(int){}
void FileSeek(int,int,int){}
uint FileWriteString(int h,string v){broker.files[broker.fd[h]]+=v;return uint(v.size());}
bool FileMove(string source,int,string dest,int){
    if(broker.brokenFile && dest.find("day-")!=string::npos)return false;
    broker.files[dest]=broker.files[source];broker.files.erase(source);return true;
}
bool FileDelete(string f,int){return broker.files.erase(f)!=0;}
bool FileIsExist(string f,int){return broker.files.count(f)>0;}
string FileReadString(int h){return broker.files.at(broker.fd[h]);}
bool FileIsEnding(int){return true;}
ulong FileSize(int h){return broker.files.at(broker.fd[h]).size();}
bool EventSetTimer(int){return true;}
void EventKillTimer(){}
ulong GetTickCount64(){return 9100;}
