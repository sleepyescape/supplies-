package ru.snabzhenets.client;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.util.regex.Pattern;

// The invitation is supplied by the tester. Only the HTTPS origin survives a restart.
public final class MainActivity extends Activity {
    private static final Pattern INVITE = Pattern.compile(
        "https://(?:[a-z0-9-]+\\.)+[a-z]{2,63}/#/invite/[a-zA-Z0-9_-]{43}");
    private SharedPreferences prefs;
    private LinearLayout root;
    private WebView web;
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout panel() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }
    private GradientDrawable box(String color, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setCornerRadius(dp(radius)); d.setColor(Color.parseColor(color)); return d;
    }
    private TextView label(LinearLayout l, String text, int size, String color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(text); t.setTextSize(size); t.setTextColor(Color.parseColor(color));
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0,dp(8),0,dp(8)); t.setLineSpacing(dp(2),1);
        l.addView(t,-1,-2); return t;
    }
    private TextView button(LinearLayout l, String text, View.OnClickListener action) {
        TextView t = label(l,text,16,"#FFFFFF",true);
        t.setGravity(Gravity.CENTER); t.setMinHeight(dp(52));t.setFocusable(true);
        t.setBackground(box("#2655DB",14)); t.setOnClickListener(action);
        return t;
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("access",MODE_PRIVATE);
        root=panel();
        root.setBackgroundColor(Color.parseColor("#F4F6FB"));
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((v,insets)->{
                Insets i=insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left,i.top,i.right,i.bottom);return insets;
            });
        }
        setContentView(root);
        String origin=prefs.getString("origin","");
        if(origin.matches("https://(?:[a-z0-9-]+\\.)+[a-z]{2,63}"))
            open(origin+"/");
        else start("");
    }
    private void start(String warning) {
        root.removeAllViews();
        if(web!=null){web.stopLoading();web.destroy();web=null;}
        ScrollView scroll=new ScrollView(this);
        LinearLayout l=panel();l.setPadding(dp(22),dp(32),dp(22),dp(22));
        scroll.addView(l);root.addView(scroll,-1,-1);
        ImageView icon=new ImageView(this);
        icon.setImageResource(getApplicationInfo().icon);
        l.addView(icon,dp(54),dp(54));
        label(l,"Снабженец",26,"#14213D",true);
        label(l,"Доступ с телефона",22,"#14213D",true);
        label(l,"Попросите владельца ноутбука создать ссылку. Вставьте её целиком. Используйте приглашение только от человека, которому доверяете.",16,"#586884",false);
        if(!warning.isEmpty())label(l,warning,15,"#AE321C",true);
        label(l,"Ссылка приглашения",14,"#14213D",true);
        EditText link=new EditText(this);
        link.setTextColor(Color.parseColor("#14213D"));link.setTextSize(16);
        link.setSingleLine(true);link.setBackground(box("#FFFFFF",14));
        link.setPadding(dp(14),dp(14),dp(14),dp(14));
        link.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        link.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        link.setHint("https://…/#/invite/…");link.setSaveEnabled(false);
        l.addView(link,-1,-2);
        l.addView(new Space(this),1,dp(16));
        button(l,"Подключиться",v->{
            String value=link.getText().toString().trim();
            if(!INVITE.matcher(value).matches()){link.setError("Нужна полная ссылка с ноутбука");return;}
            link.setText("");open(value);
        });
        label(l,"Ссылка одноразовая. Если вы уже открыли её в браузере или ноутбук перезапустили, попросите новую.",14,"#586884",false);
    }
    private void open(String url) {
        String origin="https://"+Uri.parse(url).getHost();
        root.removeAllViews();
        TextView back=label(root,"Сменить ссылку",14,"#2655DB",true);
        back.setMinHeight(dp(44));back.setGravity(Gravity.CENTER);
        back.setOnClickListener(v->{
            prefs.edit().remove("origin").apply();
            CookieManager.getInstance().removeAllCookies(null);
            start("");
        });
        web=new WebView(this);
        WebSettings settings=web.getSettings();
        settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        web.setWebViewClient(new WebViewClient(){
            public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest request){
                Uri uri=request.getUrl();
                if(uri.toString().startsWith(origin+"/"))return false;
                String scheme=uri.getScheme();
                if(request.hasGesture() && ("https".equals(scheme)||"mailto".equals(scheme)||"tel".equals(scheme))){
                    try{startActivity(new Intent(Intent.ACTION_VIEW,uri));}
                    catch(ActivityNotFoundException ex){Toast.makeText(MainActivity.this,"Нет приложения для ссылки",Toast.LENGTH_SHORT).show();}
                }
                return true;
            }
            public void onPageFinished(WebView w,String target){
                if(w==web && target.startsWith(origin+"/")){
                    prefs.edit().putString("origin",origin).apply();
                    CookieManager.getInstance().flush();
                }
            }
            public void onReceivedError(WebView w,WebResourceRequest req,WebResourceError e){
                if(req.isForMainFrame())w.post(()->{if(w==web)start("Не удалось связаться с ноутбуком. Проверьте интернет или запросите новую ссылку.");});
            }
            public void onReceivedHttpError(WebView w,WebResourceRequest req,WebResourceResponse res){
                if(req.isForMainFrame())w.post(()->{if(w==web)start("Ссылка недоступна. Попросите новое приглашение.");});
            }
        });
        root.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        web.loadUrl(url);
    }
    @Override public void onBackPressed(){
        if(web!=null && web.canGoBack())web.goBack();else super.onBackPressed();
    }
    @Override protected void onPause(){CookieManager.getInstance().flush();super.onPause();}
    @Override protected void onDestroy(){
        if(web!=null){root.removeView(web);web.destroy();web=null;}
        super.onDestroy();
    }
}
