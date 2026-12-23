package tj.parter.cinema;

import android.app.Activity;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.accessibility.AccessibilityNodeInfo;
import android.webkit.WebView;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.File;
import java.io.FileOutputStream;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Runs against the signed public APK on a dedicated Android test device.
 * Only the test APK has the runner. UI input is injected through Android.
 * Never include codes, tokens, or the full page URL in the report.
 */
public final class CheckoutInstrumentation extends Instrumentation {
    private WebView web;
    private UiAutomation ui;
    private String lang;
    private boolean print;
    private boolean runRace;
    private int index;
    private String stage = "launch";

    @Override public void onCreate(Bundle args) {
        super.onCreate(args);
        lang = args.getString("lang", "ru");
        print = "yes".equals(args.getString("print"));
        runRace = "race".equals(args.getString("scenario"));
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            index = List.of("ru", "tg", "en").indexOf(lang);
            check(index >= 0, "unknown language");
            ui = getUiAutomation();
            Intent intent = getTargetContext().getPackageManager()
                .getLaunchIntentForPackage(getTargetContext().getPackageName());
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
            Activity screen = startActivitySync(intent);
            runOnMainSync(() -> web = findWeb(screen.getWindow().getDecorView()));
            check(web != null, "no WebView");
            if (runRace) race();
            else checkout();
            result.putString("stream", "\nPASS " + lang + (runRace ? " Android race\n" : " Android checkout\n"));
            finish(Activity.RESULT_OK, result);
        } catch (Throwable error) {
            StackTraceElement[] trace = error.getStackTrace();
            String where = "";
            for (StackTraceElement line : trace) {
                if (line.getClassName().equals(getClass().getName())) where += " " + line.getLineNumber();
            }
            String reason = error instanceof AssertionError ? error.getMessage() : error.getClass().getSimpleName();
            result.putString("stream", "\nFAIL " + lang + " at " + stage + " (" + reason + ") lines" + where + "\n");
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private static WebView findWeb(View v) {
        if (v instanceof WebView w) return w;
        if (v instanceof ViewGroup group) {
            for (int i = 0; i < group.getChildCount(); i++) {
                WebView w = findWeb(group.getChildAt(i));
                if (w != null) return w;
            }
        }
        return null;
    }

    private static void check(boolean value, String reason) {
        if (!value) throw new AssertionError(reason);
    }

    private void step(String name) {
        stage = name;
        Bundle info = new Bundle();
        info.putString("stream", "\n" + lang + " · " + name);
        sendStatus(1, info);
    }

    private String local(String ru, String tg, String en) {
        return new String[] {ru, tg, en}[index];
    }

    private Object js(String code) throws Exception {
        CountDownLatch done = new CountDownLatch(1);
        AtomicReference<String> contents = new AtomicReference<>();
        runOnMainSync(() -> web.evaluateJavascript(
            "(()=>{const $=q=>document.querySelector(q);return (" + code + ")})()",
            data -> { contents.set(data); done.countDown(); }));
        if (!done.await(5, TimeUnit.SECONDS)) return JSONObject.NULL;
        String value = contents.get();
        return value == null ? JSONObject.NULL : new JSONTokener(value).nextValue();
    }

    private void until(String condition) throws Exception {
        long end = SystemClock.uptimeMillis() + 25000;
        do {
            if (Boolean.TRUE.equals(js("!!(" + condition + ")"))) return;
            SystemClock.sleep(150);
        } while (SystemClock.uptimeMillis() < end);
        throw new AssertionError("UI timeout");
    }

    private void visible(String selector) throws Exception {
        until("$(" + JSONObject.quote(selector) + ")?.getClientRects().length");
    }

    private void layout(String site) throws Exception {
        until("location.hostname === 'student" + site + ".softclub.tj' && document.documentElement.lang === '" + lang + "'");
        check(Boolean.TRUE.equals(js("document.documentElement.scrollWidth <= innerWidth + 1")), "horizontal overflow");
        check(Boolean.TRUE.equals(js("!location.href.includes('?') && !$('.apk-download')")), "unwanted link or query");
    }

    private void touch(float x, float y) {
        long t = SystemClock.uptimeMillis();
        for (int action : new int[]{ MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP }) {
            MotionEvent event = MotionEvent.obtain(t, SystemClock.uptimeMillis(), action, x, y, 0);
            event.setSource(android.view.InputDevice.SOURCE_TOUCHSCREEN);
            check(ui.injectInputEvent(event, false), "touch event rejected");
            event.recycle();
            SystemClock.sleep(65);
        }
        SystemClock.sleep(230);
    }

    private void center(String selector) throws Exception {
        visible(selector);
        js("$(" + JSONObject.quote(selector) + ").scrollIntoView({block:'center',behavior:'instant'})");
        SystemClock.sleep(350);
    }

    private void tap(String selector) throws Exception {
        center(selector);
        String q = "$(" + JSONObject.quote(selector) + ")";
        JSONArray position = (JSONArray) js("(()=>{const el=" + q + ", r=el.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;"
            + "return [x,y,innerWidth,el.contains(document.elementFromPoint(x,y)) && !el.disabled]})()");
        check(position.getBoolean(3), "control covered or disabled");
        int[] offset = new int[2];
        int[] width = new int[1];
        runOnMainSync(() -> { web.getLocationOnScreen(offset); width[0] = web.getWidth(); });
        float scale = (float) (width[0] / position.getDouble(2));
        touch(offset[0] + (float) position.getDouble(0) * scale, offset[1] + (float) position.getDouble(1) * scale);
    }

    private void nativeButton(String text) {
        long end = SystemClock.uptimeMillis() + 8000;
        while (SystemClock.uptimeMillis() < end) {
            AccessibilityNodeInfo root = ui.getRootInActiveWindow();
            if (root != null) {
                for (AccessibilityNodeInfo node : root.findAccessibilityNodeInfosByText(text)) {
                    if (node.getText() != null && node.getText().toString().equalsIgnoreCase(text)
                            && node.isVisibleToUser()) {
                        Rect rect = new Rect();
                        node.getBoundsInScreen(rect);
                        touch(rect.centerX(), rect.centerY());
                        return;
                    }
                }
            }
            SystemClock.sleep(150);
        }
        throw new AssertionError("missing Android button");
    }

    private void shot(String name) throws Exception {
        SystemClock.sleep(500);
        Bitmap image = ui.takeScreenshot();
        File dir = new File(getTargetContext().getExternalFilesDir(null), "qa");
        if (!dir.isDirectory() && !dir.mkdirs()) throw new AssertionError("QA output directory");
        try (FileOutputStream out = new FileOutputStream(new File(dir, lang + "-" + name + ".jpg"))) {
            check(image.compress(Bitmap.CompressFormat.JPEG, 90, out), "screenshot");
        } finally {
            image.recycle();
        }
    }

    private int clock(String selector) throws Exception {
        String text = js("$(" + JSONObject.quote(selector) + ").textContent.trim()").toString();
        String[] parts = text.substring(text.lastIndexOf(' ') + 1).split(":");
        return 60 * Integer.parseInt(parts[0]) + Integer.parseInt(parts[1]);
    }

    private int balance() throws Exception {
        until("/[0-9]/.test($('.wallet-button span')?.textContent)");
        return Integer.parseInt(js("$('.wallet-button span').textContent.replace(/[^0-9]/g,'')").toString());
    }

    private void label(String selector, String expected) throws Exception {
        until("$(" + JSONObject.quote(selector) + ")?.textContent.trim() === " + JSONObject.quote(expected));
    }

    private void race() throws Exception {
        step("Open 300 buyers from catalog");
        visible("a.movie");
        int initial = balance();
        tap(".language-switch select");
        nativeButton(local("Русский", "Тоҷикӣ", "English"));
        label("#now-showing", local("Сейчас в кино", "Ҳоло дар кино", "Now showing"));
        layout("7");
        visible(".race-link");
        until("$('.race-link').textContent.includes('300')");
        shot("race-catalog");
        tap(".race-link");
        label(".race-page h1", local("300 покупателей, одно место", "300 харидор, як ҷой", "300 buyers, one seat"));
        label(".race-report button", local("Запустить проверку", "Оғози санҷиш", "Run test"));
        layout("7");
        until("document.querySelectorAll('.race-dots i').length === 300");
        check(Boolean.TRUE.equals(js("!$('.race-ok,.race-issue,.race-report dl')")), "stale result before run");
        center(".race-panel");
        shot("race-start");

        step("Submit a single race and compare all 300 participants");
        tap(".race-report button");
        until("$('.race-ok,.race-issue,.race-report [role=alert]')");
        check(Boolean.TRUE.equals(js("!!$('.race-ok') && !$('.race-issue,.race-report [role=alert]')")), "unsuccessful race");
        label(".race-ok", local("Продан один билет", "Як чипта фурӯхта шуд", "One ticket sold"));
        layout("7");
        JSONArray counts = (JSONArray) js("Array.from(document.querySelectorAll('.race-report dd'),d=>parseInt(d.textContent,10))");
        check(counts.length() == 7 && counts.getInt(0) == 300 && counts.getInt(1) == 1 && counts.getInt(2) == 1
            && counts.getInt(3) == 1 && counts.getInt(4) == 299 && counts.getInt(5) == 0, "not exactly one charge and 299 conflicts");
        check(counts.getInt(6) > 0 && counts.getInt(6) < 10000, "invalid race duration");
        until("document.querySelectorAll('.race-dots i[data-winner=true]').length === 1");
        int winner = ((Number)js("Array.from(document.querySelectorAll('.race-dots i')).findIndex(el=>el.dataset.winner==='true')+1")).intValue();
        label(".race-key span:last-child", local("Победитель № ", "Ғолиб № ", "Winner #") + winner);
        JSONArray times = (JSONArray) js("Array.from(document.querySelectorAll('.race-arrivals strong'), e=>e.textContent.match(/[0-9]+/g).map(Number))");
        check(times.length() == 2 && times.getJSONArray(0).getInt(0) == winner, "winner does not match first arrival");
        int first = times.getJSONArray(0).getInt(1);
        int second = times.getJSONArray(1).getInt(1);
        check(first > 0 && first < second && winner != times.getJSONArray(1).getInt(0), "arrival ordering");
        check(Boolean.TRUE.equals(js("$('.race-report button').disabled")), "unprotected repeated tap");
        step("winner=" + winner + " first_ms=" + first + " next_ms=" + second + " counts=" + counts);
        center(".race-panel");
        shot("race-result");
        check(initial == balance(), "guest balance changed");
        step("Wait for retry and verify the catalog wallet");
        label(".race-report button", local("Проверить снова", "Такрори санҷиш", "Test again"));
        visible(".race-report button:enabled");
        center(".race-report");
        shot("race-report");
        tap(".race-page .back-link");
        visible("a.movie");
        layout("7");
        check(initial == balance(), "unexpected debit");
        step("complete");
    }

    private void checkout() throws Exception {
        step("guest, language and winter mode");
        visible("a.movie");
        int initial = balance();
        tap(".language-switch select");
        nativeButton(local("Русский", "Тоҷикӣ", "English"));
        label("#now-showing", local("Сейчас в кино", "Ҳоло дар кино", "Now showing"));
        layout("7");
        if (Boolean.TRUE.equals(js("!!$('.snowfall')"))) tap(".snow-switch");
        until("!$('.snowfall')");
        tap(".snow-switch");
        visible(".snowfall");
        shot("catalog");

        step("no timer before seat selection");
        tap("a.movie:nth-child(" + (index + 1) + ")");
        label("#seat-heading", local("Выбор места", "Интихоби ҷой", "Choose a seat"));
        visible(".chair-free:enabled");
        layout("7");
        check(Boolean.TRUE.equals(js("!$('[role=timer]') && !$('.mobile-reserve')")), "early timer");

        step("hold and change seat");
        String free = ".chair-row:nth-child(4) .chair-free:enabled";
        if (!Boolean.TRUE.equals(js("document.querySelectorAll('" + free + "').length > 1"))) free = ".chair-free:enabled";
        tap(free);
        visible(".mobile-reserve .action-hot:enabled");
        int first = clock(".mobile-reserve .seat-clock");
        check(first >= 585 && first <= 600, "initial hold");
        Object place = js("$('.mobile-reserve strong').textContent");
        SystemClock.sleep(1400);
        tap(free);
        visible(".mobile-reserve .action-hot:enabled");
        until("$('.mobile-reserve strong').textContent !== " + JSONObject.quote(place.toString()));
        int second = clock(".mobile-reserve .seat-clock");
        check(second < first && second > first - 20, "timer restarted or jumped");
        Object selected = js("$('.mobile-reserve strong').textContent");
        step("restore selected seat, timer " + first + " → " + second + " s");
        runOnMainSync(web::reload);
        SystemClock.sleep(900);
        visible(".mobile-reserve .action-hot:enabled");
        check(selected.equals(js("$('.mobile-reserve strong').textContent")), "lost selection on reload");
        check(clock(".mobile-reserve .seat-clock") <= second, "clock after reload");
        layout("7");
        center(".chair[aria-pressed=true]");
        shot("seat");

        step("10-digit code and Android clipboard");
        tap(".mobile-reserve .action-hot");
        visible(".copy-code input");
        label(".checkout-body h1", local("Место забронировано", "Ҷой банд шуд", "Seat reserved"));
        layout("7");
        String booking = js("$('.ticket-reference span').title").toString();
        check(booking.matches("[a-fA-F0-9-]{36}"), "booking identifier");
        String code = js("$('.copy-code input').value").toString();
        check(code.matches("[0-9]{10}"), "invalid payment code");
        check(clock(".checkout-clock") <= second, "checkout reset timer");
        tap(".copy-code button");
        label(".copy-code button", local("Скопировано", "Нусха шуд", "Copied"));
        tap(".checkout-body > button.btn--primary");

        step("payment host and demo card top-up");
        visible(".payment-form input");
        visible(".payment-card .link-btn");
        label(".checkout-body h1", local("Оплата билета", "Пардохти чипта", "Ticket payment"));
        layout("8");
        check(Boolean.TRUE.equals(js("!!$('.snowfall') && $('.payment-form button').disabled")), "payment state");
        check(booking.equals(js("$('.ticket-reference span').title")), "payment booking mismatch");
        check(clock(".checkout-clock") <= second, "payment reset timer");
        check(initial == balance(), "wallet changed at handoff");
        tap(".payment-card .link-btn");
        tap(".top-up-options button:first-child");
        tap(".card-dialog form .btn--primary");
        visible(".card-dialog .form-ok");
        tap(".card-dialog .btn--primary");
        until("!$('dialog[open]')");
        check(balance() == initial + 100, "incorrect top-up");
        center(".payment-form");
        shot("payment");

        step("native paste and payment");
        tap(".payment-form input");
        until("document.activeElement === $('.payment-form input')");
        SystemClock.sleep(450);
        sendKeyDownUpSync(KeyEvent.KEYCODE_PASTE);
        until("$('.payment-form input').value.length === 10");
        check(code.equals(js("$('.payment-form input').value")), "paste mismatch");
        code = null;
        if (Boolean.TRUE.equals(js("innerHeight < 500"))) {
            sendKeyDownUpSync(KeyEvent.KEYCODE_BACK);
            SystemClock.sleep(500);
        }
        tap(".payment-form button:enabled");

        step("paid receipt");
        visible(".receipt");
        label(".checkout-body h1", local("Билет оплачен", "Чипта пардохт шуд", "Ticket paid"));
        String timestamp = js("$('.receipt div:first-child dd').textContent").toString();
        String datePattern = lang.equals("en") ? "[0-9]{2}/[0-9]{2}/[0-9]{4}" : "[0-9]{2}[.][0-9]{2}[.][0-9]{4}";
        check(timestamp.matches(datePattern + ", ([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"), "receipt date and 24-hour time");
        label(".receipt div:last-child dt", local("Итого", "Ҳамагӣ", "Total"));
        label(".receipt div:last-child dd", local("100 сомони", "100 сомонӣ", "100 TJS"));
        layout("8");
        check(booking.equals(js("$('.receipt div:nth-child(3) dd').textContent")), "wrong order");
        String payment = js("$('.receipt div:nth-child(4) dd').textContent").toString();
        check(!payment.isEmpty() && !payment.equals(booking), "missing payment number");
        until("Number($('.wallet-button span').textContent.replace(/[^0-9]/g,'')) === " + initial);
        center(".receipt");
        shot("receipt");
        if (print) {
            step("Android Print Spooler");
            tap(".checkout-actions button");
            long end = SystemClock.uptimeMillis() + 12000;
            boolean printing = false;
            while (SystemClock.uptimeMillis() < end) {
                AccessibilityNodeInfo root = ui.getRootInActiveWindow();
                if (root != null && "com.android.printspooler".contentEquals(root.getPackageName())) {
                    printing = true;
                    break;
                }
                SystemClock.sleep(200);
            }
            check(printing, "print preview not opened");
            SystemClock.sleep(1800);
            shot("print");
            ui.performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK);
            SystemClock.sleep(900);
        }

        step("reload receipt and reopen from My tickets");
        runOnMainSync(web::reload);
        SystemClock.sleep(1000);
        visible(".receipt");
        check(payment.equals(js("$('.receipt div:nth-child(4) dd').textContent")), "receipt lost on refresh");
        tap(".checkout-actions a");
        String link = ".ticket--paid .ticket-actions a[href='#/checkout/" + booking + "']";
        visible(link);
        label(".wallet-head h1", local("Мои билеты", "Чиптаҳои ман", "My tickets"));
        layout("7");
        check(balance() == initial, "unexpected number of debits");
        shot("tickets");
        tap(link);
        visible(".receipt");
        layout("7");
        check(payment.equals(js("$('.receipt div:nth-child(4) dd').textContent")), "receipt mismatch");
        step("refund test order and check restored balance");
        tap(".checkout-return .link-btn");
        nativeButton(local("Подтвердить", "Тасдиқ", "Confirm"));
        label(".checkout-body h1", local("Деньги возвращены", "Маблағ баргардонида шуд", "Refund complete"));
        until("Number($('.wallet-button span').textContent.replace(/[^0-9]/g,'')) === " + (initial + 100));
        shot("refund");
        step("complete");
    }
}
