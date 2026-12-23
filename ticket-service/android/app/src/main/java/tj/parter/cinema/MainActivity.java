package tj.parter.cinema;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintManager;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.JsResult;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.window.OnBackInvokedDispatcher;

import java.io.ByteArrayInputStream;
import java.io.IOException;

public final class MainActivity extends Activity {
    private static final String ORIGIN = BuildConfig.ORIGIN;
    private static final Uri SERVER = Uri.parse(ORIGIN);
    private static final Uri PAYMENT = Uri.parse(BuildConfig.PAYMENT_ORIGIN);
    private WebView cinema;

    @Override
    @SuppressLint("SetJavaScriptEnabled")
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(Color.rgb(11, 12, 15));
        cinema = new WebView(this);
        frame.addView(cinema, new FrameLayout.LayoutParams(-1, -1));
        cinema.setBackgroundColor(Color.rgb(11, 12, 15));
        cinema.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings settings = cinema.getSettings();
        settings.setUserAgentString(settings.getUserAgentString() + " ParterAndroid/" + BuildConfig.VERSION_NAME);
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportMultipleWindows(false);
        settings.setGeolocationEnabled(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptThirdPartyCookies(cinema, false);
        if (BuildConfig.LAN) {
            cookies.setCookie(ORIGIN, "parter_device=" + getString(R.string.installation) + "; Path=/; Secure; HttpOnly; SameSite=Strict");
        }
        cinema.setWebViewClient(new CinemaClient());
        cinema.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
                if (!isTrusted(Uri.parse(url)) || isFinishing()) {
                    result.cancel();
                    return true;
                }
                boolean en = message.startsWith("[en] ");
                boolean tg = message.startsWith("[tg] ");
                new AlertDialog.Builder(MainActivity.this)
                    .setIcon(R.drawable.parter_mark)
                    .setTitle(en ? "Parter" : "Партер")
                    .setMessage(en || tg || message.startsWith("[ru] ") ? message.substring(5) : message)
                    .setNegativeButton(en ? "Back" : tg ? "Бозгашт" : "Назад", (dialog, which) -> result.cancel())
                    .setPositiveButton(en ? "Confirm" : tg ? "Тасдиқ" : "Подтвердить", (dialog, which) -> result.confirm())
                    .setOnCancelListener(dialog -> result.cancel())
                    .show();
                return true;
            }
        });
        if (Build.VERSION.SDK_INT >= 35) {
            frame.setOnApplyWindowInsetsListener((view, insets) -> {
                var safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        setContentView(frame);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }
        if (saved == null || cinema.restoreState(saved) == null) cinema.loadUrl(ORIGIN + "/");
    }

    private static boolean isTrusted(Uri url) {
        return "https".equals(url.getScheme()) && url.getUserInfo() == null
            && (SERVER.getEncodedAuthority().equals(url.getEncodedAuthority())
                || PAYMENT.getEncodedAuthority().equals(url.getEncodedAuthority()));
    }

    private final class CinemaClient extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if ("parter://print".equals(uri.toString())) {
                String current = view.getUrl();
                if (request.isForMainFrame() && request.hasGesture() && current != null) {
                    Uri page = Uri.parse(current);
                    String route = page.getFragment();
                    PrintManager printer = getSystemService(PrintManager.class);
                    if (isTrusted(page) && printer != null && route != null
                            && route.matches("/(checkout|pay)/[a-fA-F0-9-]{36}")) {
                        String name = "Parter-" + route.substring(route.lastIndexOf('/') + 1, route.lastIndexOf('/') + 9);
                        printer.print(name, view.createPrintDocumentAdapter(name), null);
                    }
                }
                return true;
            }
            return !isTrusted(uri) || !"/".equals(uri.getEncodedPath());
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            String path = uri.getPath();
            if (!isTrusted(uri) || path == null || !path.startsWith("/") || path.contains("..")) return missing();
            if (path.startsWith("/api/") || path.equals("/seats")) return null;
            if (!request.getMethod().equals("GET")) return missing();
            String name = path.equals("/") ? "index.html" : path.substring(1);
            if (!name.equals("index.html") && !name.equals("favicon.svg") && !name.startsWith("assets/")) return missing();
            String type = switch (name.substring(name.lastIndexOf('.') + 1)) {
                case "html" -> "text/html";
                case "js" -> "text/javascript";
                case "css" -> "text/css";
                case "svg" -> "image/svg+xml";
                case "webp" -> "image/webp";
                case "woff2" -> "font/woff2";
                case "woff" -> "font/woff";
                default -> "application/octet-stream";
            };
            try {
                WebResourceResponse response = new WebResourceResponse(type, type.startsWith("text/") ? "UTF-8" : null, getAssets().open(name));
                response.setResponseHeaders(java.util.Collections.singletonMap("Cache-Control", "no-store"));
                return response;
            } catch (IOException ignored) {
                return missing();
            }
        }

        private WebResourceResponse missing() {
            return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", java.util.Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
        }
    }

    private void back() {
        cinema.evaluateJavascript("(()=>{const d=document.querySelector('dialog[open]');if(d){d.dispatchEvent(new Event('cancel'));return true}return false})()", closed -> {
            if ("true".equals(closed)) return;
            if (cinema.canGoBack()) cinema.goBack();
            else finish();
        });
    }

    // API 33+ registers OnBackInvokedDispatcher in onCreate. Older phones use this callback.
    @SuppressLint("GestureBackNavigation")
    @Override public void onBackPressed() { back(); }
    @Override protected void onPause() { cinema.onPause(); super.onPause(); }
    @Override protected void onResume() { super.onResume(); cinema.onResume(); }
    @Override protected void onSaveInstanceState(Bundle state) {
        cinema.saveState(state);
        super.onSaveInstanceState(state);
    }
    @Override protected void onDestroy() {
        cinema.stopLoading();
        if (cinema.getParent() instanceof FrameLayout frame) frame.removeView(cinema);
        cinema.destroy();
        super.onDestroy();
    }
}
