package exact.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import android.text.Layout
import android.text.TextUtils
import android.view.ActionMode
import android.view.GestureDetector
import android.view.Gravity
import android.view.Menu
import android.view.MenuItem
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.view.ViewGroup
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.ScrollView
import android.widget.TextView
import dev.exact.canvas.Native
import dev.exact.canvas.NativeModule
import dev.exact.canvas.NativeModules
import dev.exact.canvas.WindowPositioned
import org.json.JSONObject
import java.util.concurrent.Executors
import kotlin.math.roundToInt

class Modules : NativeModules {
    override val modules: Map<String, NativeModule> = mapOf("chat-file" to object : NativeModule {
        override fun create(context: Context, props: JSONObject) = Preview(context)
        override fun update(view: View, props: JSONObject) =
            (view as Preview).show(props.getString("source"), props.getString("scheme"))
        override fun destroy(view: View) = (view as Preview).close()
    })
}

// Exact cannot put a sandbox on an Android WebView. Use native controls for plain text and PDFs.
// Only the HTML copy from safeHtml gets a browser, with the sandbox inside it.
private class Preview(context: Context) : FrameLayout(context), WindowPositioned {
    private val worker = Executors.newSingleThreadExecutor()
    private var source = ""
    private var ink = Color.BLACK
    private val labels = mutableListOf<TextView>()
    private var generation = 0
    private var browser: WebView? = null
    private val inset = (16 * resources.displayMetrics.density).roundToInt()

    private val content = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
    private val loading = TextView(context).apply {
        gravity = Gravity.CENTER
        textSize = 16f
        text = "Opening the file…"
    }

    init {
        addView(content, -1, -1)
        addView(loading, -1, -1)
    }

    // Measuring a long paragraph can take a frame. Keep the label until the file has a layout.
    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        super.onLayout(changed, l, t, r, b)
        if (content.childCount > 0) loading.visibility = INVISIBLE
    }

    // The inline copy belongs to the chat. Its button takes the tap and the list takes the drag.
    override fun dispatchTouchEvent(event: MotionEvent): Boolean =
        !source.endsWith("-hi.html") && super.dispatchTouchEvent(event)

    fun show(path: String, scheme: String) {
        val color = if (scheme == "dark") Color.WHITE else Color.BLACK
        if (path == source && color == ink) return
        ink = color
        if (path == source) {
            // A change of theme must not move the reader back to the top of a file.
            labels.forEach { it.setTextColor(ink) }
            return
        }
        source = path
        load(0)
    }

    fun close() {
        generation++
        closeBrowser()
        worker.shutdownNow()
    }

    private fun closeBrowser() {
        val view = browser ?: return
        browser = null
        content.removeView(view)
        view.destroy()
    }

    private fun load(number: Int) {
        val path = source
        val request = ++generation
        closeBrowser()
        labels.clear()
        content.removeAllViews()
        loading.tint()
        loading.visibility = VISIBLE
        fun display(draw: () -> Unit) = postOnAnimation {
            post { if (generation == request) draw() }
        }
        worker.execute {
            try {
                require(Regex("app:/tmp/upload/files/[A-Za-z0-9-]+(\\.txt|\\.pdf|-hi?\\.html)").matches(path))
                val fd = requireNotNull(Native.openApp(path))
                if (path.endsWith(".html")) {
                    ParcelFileDescriptor.AutoCloseInputStream(fd).use { input ->
                        // Never run half a document. Bound the copy and its escaped form in memory.
                        if (fd.statSize !in 0L..8L * 1024 * 1024) {
                            display { words("This HTML file is too large to preview.") }
                        } else {
                            val document = TextUtils.htmlEncode(input.bufferedReader().readText())
                            display { html(document) }
                        }
                    }
                } else if (path.endsWith(".txt")) {
                    val text = ParcelFileDescriptor.AutoCloseInputStream(fd).bufferedReader().use { reader ->
                        // Bound the preview in memory, even for a binary attachment.
                        val buffer = CharArray(512 * 1024)
                        var n = 0
                        while (n < buffer.size) {
                            val count = reader.read(buffer, n, buffer.size - n)
                            if (count < 0) break
                            n += count
                        }
                        if (n == 0) "This file is empty."
                        else String(buffer, 0, n) + if (reader.read() == -1) "" else "\n\nPreview ends here."
                    }
                    display { words(if ('\u0000' in text) "This file has no text preview." else text) }
                } else {
                    fd.use {
                        PdfRenderer(it).use { pdf ->
                            val count = pdf.pageCount
                            val image = pdf.openPage(number).use { page ->
                                val scale = 2048f / maxOf(page.width, page.height)
                                val bitmap = Bitmap.createBitmap((page.width * scale).roundToInt().coerceAtLeast(1),
                                    (page.height * scale).roundToInt().coerceAtLeast(1), Bitmap.Config.ARGB_8888)
                                bitmap.eraseColor(Color.WHITE)
                                page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                                bitmap
                            }
                            display { page(image, number, count) }
                        }
                    }
                }
            } catch (_: Exception) {
                display { words("This file could not be opened.") }
            }
        }
    }

    private fun TextView.tint() {
        labels.add(this)
        setTextColor(ink)
    }

    // Like a Library page, the document runs in a frame with its own opaque origin. The outer
    // page has no app bridge, file URL or permission to load anything from the device or network.
    private fun html(escaped: String) {
        val view = WebView(context)
        browser = view
        view.settings.apply {
            allowFileAccess = false
            allowContentAccess = false
            blockNetworkLoads = true
            javaScriptEnabled = true
        }
        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                if (browser === view) {
                    closeBrowser()
                    words("This file could not be opened.")
                }
                return true
            }
        }
        content.addView(view, LinearLayout.LayoutParams(-1, 0, 1f))
        val wrapper = """<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
            <style>iframe{position:fixed;inset:0;border:0;width:100%;height:100%}</style>
            <iframe sandbox="allow-scripts" srcdoc="$escaped"></iframe>"""
        view.loadDataWithBaseURL(null, wrapper, "text/html", "UTF-8", null)
    }

    private fun words(value: String) {
        // A selectable text view measures the entire file before drawing. Let the list lay out
        // just the visible sections. Break at a line, or wrap a long paragraph at a space.
        val sections = buildList {
            var start = 0
            while (value.length - start > 8192) {
                val limit = start + 8192
                val tail = value.substring(limit - 4096, limit)
                val line = tail.lastIndexOf('\n')
                val space = tail.lastIndexOf(' ')
                val end = when {
                    line >= 0 -> limit - tail.length + line
                    space >= 0 -> limit - tail.length + space + 1
                    value[limit - 1].isHighSurrogate() -> limit - 1
                    else -> limit
                }
                add(value.substring(start, end))
                start = if (line >= 0) end + 1 else end
            }
            add(value.substring(start))
        }
        content.addView(ListView(context).apply {
            divider = null
            setPadding(inset, inset, inset, inset)
            clipToPadding = false
            setItemsCanFocus(true)
            adapter = object : ArrayAdapter<String>(context, 0, sections) {
                override fun areAllItemsEnabled() = false
                override fun isEnabled(position: Int) = false
                override fun getView(position: Int, reused: View?, parent: ViewGroup): View {
                    val part = reused as? TextView ?: TextView(context).apply {
                        tint()
                        textSize = 16f
                        includeFontPadding = false
                        breakStrategy = Layout.BREAK_STRATEGY_SIMPLE
                        setTextIsSelectable(true)
                        // After Copy or Back, a focused text view scrolls its old selection into
                        // view on a theme change and hands focus to the composer on dismissal.
                        customSelectionActionModeCallback = object : ActionMode.Callback {
                            override fun onCreateActionMode(mode: ActionMode, menu: Menu) = true
                            override fun onPrepareActionMode(mode: ActionMode, menu: Menu) = false
                            override fun onActionItemClicked(mode: ActionMode, item: MenuItem) = false
                            override fun onDestroyActionMode(mode: ActionMode) {
                                post { if (isFocused && !hasSelection()) clearFocus() }
                            }
                        }
                    }
                    part.text = sections[position]
                    return part
                }
            }
        }, LinearLayout.LayoutParams(-1, 0, 1f))
    }

    private fun page(image: Bitmap, number: Int, count: Int) {
        val position = "Page ${number + 1} of $count"
        content.addView(PdfPage(context, image).apply { contentDescription = position }, LinearLayout.LayoutParams(-1, 0, 1f))
        if (count > 1) content.addView(LinearLayout(context).apply {
            gravity = Gravity.CENTER
            fun step(label: String, to: Int) = addView(Button(context, null, android.R.attr.borderlessButtonStyle).apply {
                // Keep both actions within reach on a narrow screen at the largest text size.
                contentDescription = label
                text = if (to < number) "‹" else "›"
                textSize = 24f
                isAllCaps = false
                isEnabled = to in 0 until count
                alpha = if (isEnabled) 1f else 0.38f
                tint()
                setOnClickListener { load(to) }
            }, 3 * inset, -2)
            step("Previous", number - 1)
            addView(TextView(context).apply {
                text = "${number + 1} / $count"
                contentDescription = position
                gravity = Gravity.CENTER
                tint()
            })
            step("Next", number + 1)
        }, -1, -2)
    }
}

// Fit the sheet to the screen, then let the reader pinch or double tap to read small type.
// The scroll views keep native scrolling and accessibility as the picture grows in either direction.
private class PdfPage(context: Context, image: Bitmap) : ScrollView(context) {
    private var zoom = 1f
    private var pageWidth = 1
    private var anchor: Pair<Int, Int>? = null
    private val picture = object : ImageView(context) {
        // The horizontal scroll view measures without a width constraint, even for a fixed width.
        override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
            val w = (pageWidth * zoom).roundToInt()
            setMeasuredDimension(w, (w.toFloat() * image.height / image.width).roundToInt())
        }
    }.apply { setImageBitmap(image) }
    private val pan = HorizontalScrollView(context).apply { addView(picture) }

    init { addView(pan, -1, -2) }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        pageWidth = MeasureSpec.getSize(widthMeasureSpec)
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    private fun resize(factor: Float, x: Float, y: Float) {
        val next = factor.coerceIn(1f, 5f)
        if (next == zoom) return
        val change = next / zoom
        zoom = next
        val (left, top) = anchor ?: (pan.scrollX to scrollY)
        anchor = ((left + x) * change - x).roundToInt() to ((top + y) * change - y).roundToInt()
        picture.requestLayout()
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        super.onLayout(changed, l, t, r, b)
        // Scrolling before layout clamps the new position to the old page bounds.
        anchor?.let { (x, y) ->
            pan.scrollTo(x, 0)
            scrollTo(0, y)
            anchor = null
        }
    }

    private val scale = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(d: ScaleGestureDetector): Boolean {
            resize(zoom * d.scaleFactor, d.focusX, d.focusY)
            return true
        }
    }).apply { isQuickScaleEnabled = false }
    private val taps = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true
        override fun onDoubleTap(e: MotionEvent): Boolean {
            resize(if (zoom > 1f) 1f else 2.5f, e.x, e.y)
            return true
        }
    })

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        taps.onTouchEvent(event)
        scale.onTouchEvent(event)
        return scale.isInProgress || super.dispatchTouchEvent(event)
    }
}
