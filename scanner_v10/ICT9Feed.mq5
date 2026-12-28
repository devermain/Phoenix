// ICT 2022 Scanner v9. Attach this read-only script to one M1, M3 or M5 chart.
// No account identifier, credential, order operation, DLL or network call.
#property strict
#property version "9.00"
#property script_show_inputs
#property description "Publish the chart's closed candles to Common\\Files\\ICT9."
input int ClosedBars=1600; // Maximum number of closed bars in each snapshot
input bool DetectClock=true; // Estimate server minus UTC from the terminal
input int UTCOffsetMinutes=120; // Only used with DetectClock=false

bool ValidSymbol(const string name)
{
   string allowed="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._#+-";
   if(StringLen(name)<1 || StringLen(name)>64 || StringFind(name,"..")>=0)
      return false;
   for(int i=0;i<StringLen(name);i++)
      if(StringFind(allowed,StringSubstr(name,i,1))<0)
         return false;
   return true;
}

bool SendFrame(const string path,const int mins,const long offset,
               const datetime written,const datetime tick,MqlRates &bars[],const int n)
{
   string server=AccountInfoString(ACCOUNT_SERVER);
   if(server=="" || StringFind(server,"\t")>=0) return false;
   string tmp=path+"."+IntegerToString(ChartID())+".tmp";
   int f=FileOpen(tmp,FILE_COMMON|FILE_WRITE|FILE_CSV|FILE_ANSI,9,CP_UTF8);
   if(f==INVALID_HANDLE) return false;
   // Only publish the time of the forming bar. Its prices never leave MT5.
   bool ok=FileWrite(f,"ICT9",_Symbol,mins,server,offset,(long)written,
                     (long)tick-offset,(long)bars[n-1].time-offset,n-1)>0;
   for(int i=0;i<n-1 && ok;i++)
      ok=FileWrite(f,(long)bars[i].time-offset,DoubleToString(bars[i].open,_Digits),
                   DoubleToString(bars[i].high,_Digits),DoubleToString(bars[i].low,_Digits),
                   DoubleToString(bars[i].close,_Digits))>0;
   if(ok) ok=FileWrite(f,"END",n-1)>0;
   FileClose(f);
   if(!ok) return false;
   return FileMove(tmp,FILE_COMMON,path,FILE_COMMON|FILE_REWRITE);
}

int OnStart()
{
   const int mins=PeriodSeconds(_Period)/60;
   if((mins!=1 && mins!=3 && mins!=5) || !ValidSymbol(_Symbol) ||
      ClosedBars<60 || ClosedBars>50000 || MathAbs(UTCOffsetMinutes)>840)
   {
      Print("ICT9 needs an M1, M3 or M5 chart, a standard symbol and 60 to 50000 closed bars.");
      return 1;
   }
   string path="ICT9\\"+_Symbol+".M"+IntegerToString(mins)+".tsv";
   Print("ICT9 publishing to ",TerminalInfoString(TERMINAL_COMMONDATA_PATH),"\\Files\\",path);
   MqlRates rates[];
   ArraySetAsSeries(rates,false);
   datetime sent=0,active=0;
   long last_offset=999999;
   bool failed=false;
   while(!IsStopped())
   {
      MqlTick quote={};
      if(!TerminalInfoInteger(TERMINAL_CONNECTED) || !SymbolInfoTick(_Symbol,quote) || quote.time<=0)
      {
         Sleep(2000);
         continue;
      }
      datetime now=TimeGMT();
      long delta=DetectClock ? (long)MathRound(((long)TimeTradeServer()-(long)now)/900.0)*900 :
                               (long)UTCOffsetMinutes*60;
      if(MathAbs(delta)>50400 || (long)quote.time-delta>(long)now+3 ||
         (long)now-((long)quote.time-delta)>90)
      {
         if(!failed) Print("ICT9 waiting for a fresh tick and consistent UTC offset.");
         failed=true;
         Sleep(2000);
         continue;
      }
      // Refresh on a new candle or at least every ten seconds while active.
      if(quote.time<active+mins*60 && now-sent<10 && last_offset==delta)
      {
         Sleep(1000);
         continue;
      }
      ResetLastError();
      int n=CopyRates(_Symbol,_Period,0,ClosedBars+1,rates);
      if(n<2 || rates[n-1].time>quote.time || quote.time>=rates[n-1].time+mins*60 ||
         !SendFrame(path,mins,delta,now,quote.time,rates,n))
      {
         if(!failed) Print("ICT9 waiting for history or file access. Code ",GetLastError());
         failed=true;
         Sleep(2000);
         continue;
      }
      if(failed || last_offset!=delta)
         Print("ICT9 ready. ",n-1," closed bars. Server minus UTC in seconds ",delta);
      failed=false;
      sent=now;
      active=rates[n-1].time;
      last_offset=delta;
      Sleep(1000);
   }
   return 0;
}
