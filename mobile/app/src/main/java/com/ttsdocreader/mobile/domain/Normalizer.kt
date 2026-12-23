package com.ttsdocreader.mobile.domain

/** Port of the backend normalizer (normalizer.py): expand numbers, dates,
 * currencies, units, abbreviations and initialisms into speakable words. */
object Normalizer {

    private val MONTHS = listOf(
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    )
    private val UNITS = listOf(
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
    )
    private val TENS = listOf("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")

    private val ABBREVIATIONS: Map<String, String> = mapOf(
        "mr." to "Mister", "mrs." to "Misses", "ms." to "Miss", "dr." to "Doctor",
        "prof." to "Professor", "sr." to "Senior", "jr." to "Junior", "st." to "Saint",
        "vs." to "versus", "etc." to "and so on", "e.g." to "for example", "i.e." to "that is",
        "et al." to "and others", "p." to "page", "pp." to "pages", "fig." to "Figure",
        "figs." to "Figures", "no." to "number", "nos." to "numbers", "vol." to "volume",
        "ed." to "edition", "approx." to "approximately", "dept." to "department",
        "est." to "established", "ca." to "approximately", "cf." to "compare",
        "a.m." to "a m", "p.m." to "p m", "inc." to "Incorporated", "ltd." to "Limited",
        "u.s.a." to "U S A", "u.s." to "U S", "u.k." to "U K",
    )
    private val INITIALISMS: Map<String, String> = mapOf(
        "USA" to "U S A", "US" to "U S", "UK" to "U K", "EU" to "E U", "UN" to "U N",
        "API" to "A P I", "PDF" to "P D F", "OCR" to "O C R", "ISBN" to "I S B N",
        "DOI" to "D O I", "BBC" to "B B C", "TV" to "T V", "PC" to "P C", "AI" to "A I",
        "FAQ" to "F A Q", "URL" to "U R L", "CPU" to "C P U", "GPS" to "G P S",
    )
    private val PRONOUNCED = setOf("NASA", "NATO", "SCUBA", "LASER", "RADAR", "UNESCO", "COVID")
    private val UNITS_MAP: Map<String, String> = mapOf(
        "km" to "kilometers", "cm" to "centimeters", "mm" to "millimeters", "kg" to "kilograms",
        "g" to "grams", "mg" to "milligrams", "lb" to "pounds", "lbs" to "pounds", "oz" to "ounces",
        "ft" to "feet", "yd" to "yards", "mi" to "miles", "mph" to "miles per hour",
        "km/h" to "kilometers per hour", "sec" to "seconds", "secs" to "seconds",
        "min" to "minutes", "mins" to "minutes", "hr" to "hours", "hrs" to "hours",
        "kb" to "kilobytes", "mb" to "megabytes", "gb" to "gigabytes", "hz" to "hertz",
    )
    private val CURRENCIES = mapOf('$' to ("dollars" to "cents"), '£' to ("pounds" to "pence"), '€' to ("euros" to "cents"))

    fun intToWords(n0: Int): String {
        var n = n0
        if (n == 0) return "zero"
        if (n < 0) return "minus " + intToWords(-n)
        val parts = mutableListOf<String>()
        for ((value, name) in listOf(1_000_000_000 to "billion", 1_000_000 to "million", 1_000 to "thousand")) {
            if (n >= value) {
                val q = n / value; n %= value
                parts += "${intToWords(q)} $name"
            }
        }
        if (n >= 100) {
            val q = n / 100; n %= 100
            parts += "${UNITS[q]} hundred"
        }
        if (n >= 20) {
            val q = n / 10; n %= 10
            parts += TENS[q] + (if (n > 0) "-${UNITS[n]}" else "")
        } else if (n > 0) {
            parts += UNITS[n]
        }
        return parts.joinToString(" ")
    }

    private val ORDINAL_SPECIAL = mapOf(
        "one" to "first", "two" to "second", "three" to "third", "five" to "fifth",
        "eight" to "eighth", "nine" to "ninth", "twelve" to "twelfth",
    )

    fun ordinalize(phrase: String): String {
        val words = phrase.replace("-", " ").split(" ").filter { it.isNotEmpty() }.toMutableList()
        val last = words.last()
        words[words.lastIndex] = when {
            last in ORDINAL_SPECIAL -> ORDINAL_SPECIAL[last]!!
            last.endsWith("y") -> last.dropLast(1) + "ieth"
            last == "hundred" -> "hundredth"
            last == "thousand" -> "thousandth"
            last == "million" -> "millionth"
            last.endsWith("ve") -> last.dropLast(2) + "fth"
            else -> last + "th"
        }
        return words.joinToString(" ")
    }

    fun ordinalWords(n: Int): String = ordinalize(intToWords(n))

    fun yearToWords(y: Int): String = when {
        y in 2000..2009 -> "two thousand" + if (y % 100 > 0) " ${intToWords(y % 100)}" else ""
        y in 2010..2099 -> "twenty ${if (y % 100 < 20) UNITS[y % 100] else intToWords(y % 100)}"
        y in 1900..1999 -> if (y % 100 > 0) "nineteen ${intToWords(y % 100)}" else "nineteen hundred"
        y in 1800..1899 -> if (y % 100 > 0) "eighteen ${intToWords(y % 100)}" else "eighteen hundred"
        y in 1700..1799 -> if (y % 100 > 0) "seventeen ${intToWords(y % 100)}" else "seventeen hundred"
        else -> intToWords(y)
    }

    fun numberTokenToWords(token0: String): String {
        var token = token0.replace(",", "")
        val neg = token.startsWith("-")
        token = token.trimStart('-')
        val base = if ("." in token) {
            val (ip, fp) = token.split(".", limit = 2)
            val digits = fp.filter { it.isDigit() }.map { UNITS[it.digitToInt()] }.joinToString(" ")
            "${intToWords(if (ip.isEmpty()) 0 else ip.toInt())} point $digits"
        } else {
            val v = token.toInt()
            if (v in 1000..2099) yearToWords(v) else intToWords(v)
        }
        return if (neg) "minus $base" else base
    }

    fun romanToInt(s0: String): Int? {
        val s = s0.uppercase()
        if (s.isEmpty() || !Regex("M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})").matches(s)) return null
        val vals = mapOf('I' to 1, 'V' to 5, 'X' to 10, 'L' to 50, 'C' to 100, 'D' to 500, 'M' to 1000)
        var total = 0; var prev = 0
        for (ch in s.reversed()) {
            val v = vals[ch] ?: return null
            total += if (v >= prev) v else -v
            prev = maxOf(prev, v)
        }
        return total
    }

    private fun monthName(nameOrNum: String): String =
        if (nameOrNum[0].isDigit()) {
            val n = nameOrNum.toInt()
            if (n in 1..12) MONTHS[n - 1] else nameOrNum
        } else nameOrNum.replaceFirstChar { it.titlecase() }.lowercase().replaceFirstChar { it.titlecase() }

    fun normalize(text0: String): String {
        if (text0.isEmpty()) return text0
        var s = text0
        val trimmed = s.trim()
        if (trimmed.all { it.isUpperCase() } && Regex("[IVXLCDM]{1,7}").matches(trimmed)) {
            romanToInt(trimmed)?.let { return intToWords(it) }
        }
        s = s.replace('’', '\'').replace('‘', '\'').replace('“', '"').replace('”', '"')
            .replace('–', '-').replace("—", " — ").replace('\u00a0', ' ')
        s = Regex("https?://\\S+|www\\.\\S+").replace(s, "the following link")
        s = Regex("\\S+@\\S+\\.\\S+").replace(s, "an email address")

        s = Regex("\\b(\\d{4})-(\\d{1,2})-(\\d{1,2})\\b").replace(s) { m ->
            val (y, mo, d) = m.groupValues.drop(1).map { it.toInt() }
            "${monthName(mo.toString())} ${ordinalWords(d)}, ${yearToWords(y)}"
        }
        val monPat = "(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\\.?"
        s = Regex("\\b$monPat\\s+(\\d{1,2})(?:st|nd|rd|th)?,?\\s+(\\d{4})\\b", RegexOption.IGNORE_CASE).replace(s) { m ->
            "${monthName(m.groupValues[1])} ${ordinalWords(m.groupValues[2].toInt())}, ${yearToWords(m.groupValues[3].toInt())}"
        }
        s = Regex("\\b(\\d{1,2})(?:st|nd|rd|th)?\\s+(?:of\\s+)?$monPat,?\\s+(\\d{4})\\b", RegexOption.IGNORE_CASE).replace(s) { m ->
            "${monthName(m.groupValues[2])} ${ordinalWords(m.groupValues[1].toInt())}, ${yearToWords(m.groupValues[3].toInt())}"
        }
        s = Regex("\\b(\\d{1,2})/(\\d{1,2})/(\\d{4})\\b").replace(s) { m ->
            val mo = m.groupValues[1].toInt()
            if (mo in 1..12) "${monthName(mo.toString())} ${ordinalWords(m.groupValues[2].toInt())}, ${yearToWords(m.groupValues[3].toInt())}"
            else m.value
        }
        s = Regex("\\b(\\d{1,2}):(\\d{2})(?::\\d{2})?\\s*([ap]\\.?m\\.?)?\\b", RegexOption.IGNORE_CASE).replace(s) { m ->
            val h = m.groupValues[1].toInt(); val mi = m.groupValues[2].toInt()
            val mer = m.groupValues.getOrNull(3)?.lowercase()?.replace(".", "") ?: ""
            var base = when {
                mi == 0 -> "${intToWords(h)} o'clock"
                mi < 10 -> "${intToWords(h)} oh ${UNITS[mi]}"
                else -> "${intToWords(h)} ${intToWords(mi)}"
            }
            if (mer == "am" && h < 12) base += " in the morning"
            else if (mer == "pm") base += if (h >= 17) " in the evening" else " in the afternoon"
            base
        }
        s = Regex("([\\$£€])\\s*(\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|\\d+(?:\\.\\d+)?)").replace(s) { m ->
            val sym = m.groupValues[1][0]
            val (majorWord, minorWord) = CURRENCIES[sym]!!
            val tok = m.groupValues[2].replace(",", "")
            val major: Int; var cents = 0
            if ("." in tok) {
                val (ip, fp) = tok.split(".", limit = 2)
                major = if (ip.isEmpty()) 0 else ip.toInt()
                cents = (fp + "00").substring(0, 2).toInt()
            } else major = tok.toInt()
            var out = "${intToWords(major)} ${if (major == 1) majorWord.dropLast(1) else majorWord}"
            if (cents > 0) out += " and ${intToWords(cents)} $minorWord"
            out
        }
        s = Regex("(-?\\d+(?:\\.\\d+)?)\\s*%").replace(s) { "${numberTokenToWords(it.groupValues[1])} percent" }
        s = Regex("(-?\\d+(?:\\.\\d+)?)\\s*°\\s*([CFcf])").replace(s) { m ->
            "${numberTokenToWords(m.groupValues[1])} degrees ${if (m.groupValues[2].uppercase() == "C") "Celsius" else "Fahrenheit"}"
        }
        s = Regex("\\b(\\d{1,4})/(\\d{1,4})\\b").replace(s) { m ->
            val n = m.groupValues[1].toInt(); val d = m.groupValues[2].toInt()
            if (d == 0 || n >= d * 10) m.value else when {
                d == 2 -> if (n == 1) "one half" else "${intToWords(n)} halves"
                d == 4 -> if (n == 1) "one quarter" else "${intToWords(n)} quarters"
                n == 1 -> ordinalWords(d)
                else -> "${intToWords(n)} ${ordinalWords(d)}s"
            }
        }
        s = Regex("\\b(\\d{4})\\s*-\\s*(\\d{4})\\b").replace(s) { m ->
            "${yearToWords(m.groupValues[1].toInt())} to ${yearToWords(m.groupValues[2].toInt())}"
        }
        s = Regex("\\b(\\d+(?:\\.\\d+)?)\\s*-\\s*(\\d+(?:\\.\\d+)?)\\b").replace(s) { m ->
            "${numberTokenToWords(m.groupValues[1])} to ${numberTokenToWords(m.groupValues[2])}"
        }
        val unitAlt = UNITS_MAP.keys.sortedByDescending { it.length }.joinToString("|") { Regex.escape(it) }
        s = Regex("\\b(-?\\d+(?:,\\d{3})*(?:\\.\\d+)?)\\s*($unitAlt)\\b\\.?", RegexOption.IGNORE_CASE).replace(s) { m ->
            "${numberTokenToWords(m.groupValues[1])} ${UNITS_MAP[m.groupValues[2].lowercase()]}"
        }
        s = Regex("\\b(-?\\d+(?:\\.\\d+)?)\\s+in\\.(?=\\s|$)").replace(s) { m ->
            "${numberTokenToWords(m.groupValues[1])} inches"
        }
        s = Regex("\\b(\\d+)(st|nd|rd|th)\\b", RegexOption.IGNORE_CASE).replace(s) { ordinalWords(it.groupValues[1].toInt()) }
        s = Regex("(?<![\\w.])-?\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|-?\\d+\\.\\d+|-?\\d+")
            .replace(s) { numberTokenToWords(it.value) }
        s = Regex("\\b(Chapter|Part|Volume|Book|Act|Scene|Page|Figure|Table|Appendix|Section|World War|Canto)\\s+([IVXLCDM]{2,})\\b", RegexOption.IGNORE_CASE)
            .replace(s) { m ->
                val v = romanToInt(m.groupValues[2])
                if (v == null) m.value else "${m.groupValues[1]} ${intToWords(v)}"
            }
        s = Regex("\\b([IVXLCDM]{2,})\\s+century\\b", RegexOption.IGNORE_CASE).replace(s) { m ->
            romanToInt(m.groupValues[1])?.let { "${ordinalWords(it)} century" } ?: m.value
        }
        for ((key, value) in ABBREVIATIONS.entries.sortedByDescending { it.key.length }) {
            s = Regex("(?<![\\w])${Regex.escape(key)}(?=(?:\\s|[.,;:!?\"')\\]]|$))", RegexOption.IGNORE_CASE).replace(s, value)
        }
        s = Regex("\\b[A-Z]{2,6}\\b").replace(s) { m ->
            val tok = m.value
            INITIALISMS[tok] ?: if (tok in PRONOUNCED || tok.length > 3) tok else tok.map { it.toString() }.joinToString(" ")
        }
        s = s.replace(Regex("\\s+"), " ").trim()
        s = Regex("\\s+([.,;:!?])").replace(s) { it.groupValues[1] }
        return s
    }
}
