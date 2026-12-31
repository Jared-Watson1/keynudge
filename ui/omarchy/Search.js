.pragma library
// Searches the same way as keynudge/core/search.py. tests/test_palette.py compares the two.

var MODIFIERS = ["SUPER", "CTRL", "ALT", "SHIFT"]

function own(table, name) {
  return Object.prototype.hasOwnProperty.call(table, name) ? table[name] : undefined
}

// "win+q" as "SUPER+Q", or "" if it does not name a hotkey.
function combo(text, spelling) {
  var held = {}
  var rest = text
  var match
  while ((match = rest.match(/^([^\s+]+)\+(.*)$/))) {
    var modifier = own(spelling.modifiers, match[1].toUpperCase())
    if (!modifier) break
    held[modifier] = true
    rest = match[2]
  }
  if (!rest || rest.indexOf("+", 1) !== -1 || own(spelling.modifiers, rest.toUpperCase())) return ""
  var key = rest.toUpperCase()
  if (rest.length > 1) key = own(spelling.keys, key) || key
  var plain = own(spelling.shifted, key)
  if (plain) {
    key = plain
    held.SHIFT = true
  }
  return MODIFIERS.filter(function(name) { return held[name] }).concat(key).join("+")
}

function find(hotkeys, words, spelling) {
  var terms = words.replace(/\s*\+\s*(?=\S)/g, "+").split(/\s+/).filter(Boolean).map(function(term) {
    return { text: term.toLowerCase(), keys: term.indexOf("+", 1) > 0 ? combo(term, spelling) : "" }
  })
  return hotkeys.filter(function(hotkey) {
    return terms.every(function(term) {
      if (term.keys) return hotkey.steps.indexOf(term.keys) !== -1
      // One letter is in nearly every action, so it has to be a whole word.
      var text = term.text.length === 1 ? hotkey.text.split(/\s+/) : hotkey.text
      return text.indexOf(term.text) !== -1 || hotkey.names.indexOf(term.text) !== -1
    })
  })
}
