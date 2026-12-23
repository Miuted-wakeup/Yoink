package com.descargador

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.os.Bundle
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView

/**
 * Sessions opened inside the app, kept as a cookies.txt file in its private folder. The engine
 * only sends each cookie to its own site.
 */
object Sessions {
    /** [proof] is a cookie that only exists after signing in, for sites that also give some to visitors. */
    class Site(val name: String, val login: String, vararg val domains: String, val proof: String? = null)

    private val YOUTUBE = Site(
        "YouTube",
        "https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true&hl=es&continue=" +
            "https%3A%2F%2Fm.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue%26app%3Dm%26hl%3Des%26next%3D%252F",
        "youtube.com", "youtu.be", proof = "LOGIN_INFO",
    )
    val SITES = listOf(
        YOUTUBE,
        Site("Instagram", "https://www.instagram.com/accounts/login/", "instagram.com"),
        Site("TikTok", "https://www.tiktok.com/login", "tiktok.com"),
        Site("X (Twitter)", "https://x.com/i/flow/login", "x.com", "twitter.com"),
        Site("Facebook", "https://m.facebook.com/login", "facebook.com"),
        Site("Reddit", "https://www.reddit.com/login", "reddit.com"),
    )
    val open = mutableStateListOf<String>()

    init {
        refresh()
    }

    private fun lines(): List<List<String>> = runCatching { Settings.cookiesFile.readLines() }.getOrDefault(emptyList())
        .map { it.removePrefix("#HttpOnly_").split('\t') }.filter { it.size == 7 && !it[0].startsWith("#") }

    private fun belongs(host: String, site: Site) = site.domains.any { host == it || host.endsWith(".$it") }

    private fun belongs(line: List<String>, site: Site) = belongs(line[0].trimStart('.'), site)

    private fun signedIn(lines: List<List<String>>, site: Site) =
        lines.any { belongs(it, site) && (site.proof == null || it[5] == site.proof) }

    /** Whether there is a session for the site of a link. */
    fun isOpen(url: String): Boolean {
        val host = Uri.parse(url).host.orEmpty()
        return SITES.any { it.name in open && belongs(host, it) }
    }

    /** Google distrusts a web view that hides what it is; other sites reject the ones that say it. */
    fun hidesWebView(site: Site) = site !== YOUTUBE

    private fun write(lines: List<List<String>>) {
        val file = Settings.cookiesFile
        if (lines.isEmpty()) file.delete()
        else file.writeText("# Netscape HTTP Cookie File\n" + lines.joinToString("") { it.joinToString("\t") + "\n" })
        refresh()
    }

    private fun refresh() {
        val lines = lines()
        open.clear()
        open.addAll(SITES.filter { signedIn(lines, it) }.map { it.name })
        Settings.refreshCookies()
    }

    /** Take the cookies of the web view; false when the user has not signed in. */
    fun save(site: Site): Boolean {
        val expires = (System.currentTimeMillis() / 1000 + 365L * 24 * 3600).toString()
        val found = site.domains.flatMap { domain ->
            listOf("https://www.$domain/", "https://$domain/").flatMap { address ->
                CookieManager.getInstance().getCookie(address).orEmpty().split("; ").filter { '=' in it }
            }.distinctBy { it.substringBefore('=') }.map {
                listOf(".$domain", "TRUE", "/", "TRUE", expires, it.substringBefore('='), it.substringAfter('='))
            }
        }
        if (!signedIn(found, site)) return false
        write(lines().filterNot { belongs(it, site) } + found)
        // YouTube renews the session of an open page and that would cancel the copy.
        CookieManager.getInstance().removeAllCookies(null)
        return true
    }

    fun close(site: Site) {
        write(lines().filterNot { belongs(it, site) })
        CookieManager.getInstance().removeAllCookies(null)
    }

    fun import(context: Context, uri: Uri): String {
        val text = runCatching {
            context.contentResolver.openInputStream(uri)!!.use { it.reader().readText() }
        }.getOrNull() ?: return "No se pudo leer el archivo."
        val read = text.lines().map { it.removePrefix("#HttpOnly_").split('\t') }.filter { it.size == 7 && !it[0].startsWith("#") }
        if (read.isEmpty()) return "Ese archivo no tiene cookies en formato cookies.txt."
        val names = read.map { it[0] to it[5] }.toSet()
        write(lines().filterNot { (it[0] to it[5]) in names } + read)
        return "Cookies importadas."
    }
}

/** Page of a site where the user signs in; the app only keeps the resulting cookies. */
class SessionActivity : ComponentActivity() {
    private lateinit var site: Sessions.Site
    private var web: WebView? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        site = Sessions.SITES.firstOrNull { it.name == intent.getStringExtra(SITE) } ?: return finish()
        setContent {
            EditionTheme(edition(Settings.edition)) {
                val edition = LocalEdition.current
                BackHandler { web?.takeIf { it.canGoBack() }?.goBack() ?: finish() }
                Column(Modifier.fillMaxSize().background(edition.sheet).safeDrawingPadding()) {
                    Row(Modifier.fillMaxWidth().height(64.u).padding(horizontal = 16.u), verticalAlignment = Alignment.CenterVertically) {
                        Label("Inicia sesión en ${site.name} y toca Listo", Modifier.weight(1f), 15, lines = 2)
                        Spacer(Modifier.width(10.u))
                        PlateButton("Listo", Modifier.size(100.u, 44.u), true) {
                            CookieManager.getInstance().flush()
                            if (Sessions.save(site)) {
                                toast("Sesión guardada.")
                                finish()
                            } else toast("Todavía no has iniciado sesión.")
                        }
                    }
                    AndroidView(::createWeb, Modifier.fillMaxSize()) { if (it.url == null) it.loadUrl(site.login) }
                }
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun createWeb(context: Context) = WebView(context).apply {
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        if (Sessions.hidesWebView(site)) settings.userAgentString = settings.userAgentString.replace("; wv", "")
        CookieManager.getInstance().setAcceptThirdPartyCookies(this, true)
        webViewClient = object : WebViewClient() {
            // Links to open other apps are ignored.
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) =
                request.url.scheme != "https" && request.url.scheme != "http"
        }
        web = this
    }

    override fun onDestroy() {
        web?.destroy()
        super.onDestroy()
    }

    companion object {
        const val SITE = "site"
    }
}
