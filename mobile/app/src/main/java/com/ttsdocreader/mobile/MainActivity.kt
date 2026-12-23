package com.ttsdocreader.mobile

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewAssetLoader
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
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    companion object { private const val FILE_CHOOSER_REQUEST = 1001 }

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

            // File inputs (<input type=file> in Library/Sampler) do nothing
            // unless the host shows a chooser — route to the system picker.
            override fun onShowFileChooser(
                webView: WebView,
                filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams,
            ): Boolean {
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = filePathCallback
                return try {
                    startActivityForResult(fileChooserParams.createIntent(), FILE_CHOOSER_REQUEST)
                    true
                } catch (e: Exception) {
                    this@MainActivity.filePathCallback = null
                    false
                }
            }
        }
        // Serve APK assets over a virtual HTTPS origin: plain file:// would
        // block ES-module scripts and break storage. SPA routes are served
        // by the hash router in the frontend, so a static handler suffices.
        val assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()
        view.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView,
                request: WebResourceRequest,
            ): WebResourceResponse? = assetLoader.shouldInterceptRequest(request.url)
        }
        view.addJavascriptInterface(b, "AndroidBridge")
        view.loadUrl("https://appassets.androidplatform.net/assets/index.html")
        setContentView(view)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == FILE_CHOOSER_REQUEST) {
            val callback = filePathCallback
            filePathCallback = null
            callback?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data))
        } else {
            super.onActivityResult(requestCode, resultCode, data)
        }
    }

    override fun onDestroy() {
        filePathCallback?.onReceiveValue(null)
        filePathCallback = null
        bridge?.dispose()
        webView?.destroy()
        super.onDestroy()
    }
}
