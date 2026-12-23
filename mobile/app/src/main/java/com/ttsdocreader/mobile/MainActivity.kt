package com.ttsdocreader.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.os.Bundle
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.ttsdocreader.mobile.bridge.AndroidBridge

/**
 * Hosts the identical React frontend (built into assets/www) in a WebView.
 * No UI is redesigned here — the web UI is the app UI, responsively laid
 * out as designed; Kotlin provides native bridges underneath it.
 */
class MainActivity : Activity() {
    private var webView: WebView? = null
    private var bridge: AndroidBridge? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        PDFBoxResourceLoader.init(applicationContext)
        val view = WebView(this)
        webView = view
        val b = AndroidBridge(applicationContext) { js ->
            view.post { view.evaluateJavascript(js, null) }
        }
        bridge = b
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            allowFileAccess = true
            allowContentAccess = false
            mediaPlaybackRequiresUserGesture = false
            loadWithOverviewMode = true
            useWideViewPort = true
        }
        view.webChromeClient = object : WebChromeClient() {
            // Grant mic capture for the Sampler (recording stays on-device).
            override fun onPermissionRequest(request: PermissionRequest) {
                request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
            }
        }
        view.webViewClient = WebViewClient()
        view.addJavascriptInterface(b, "AndroidBridge")
        view.loadUrl("file:///android_asset/index.html")
        setContentView(view)
    }

    override fun onDestroy() {
        bridge?.dispose()
        webView?.destroy()
        super.onDestroy()
    }
}
