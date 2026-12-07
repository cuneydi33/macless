extends Node2D
## The macless example: a few orbiting dots and a ring wherever you tap. Everything is drawn in code,
## so the project is three small files.

const BG := Color("#0f1729")
const WARM := Color("#ff6b4a")
const GOLD := Color("#ffd166")
const RING_LIFE := 1.4

var rings: Array = []  # [position, age]
var t := 0.0


func _ready() -> void:
	print("macless hello is running on ", OS.get_model_name(), " (", OS.get_name(), " ", OS.get_version(), ")")


func _process(delta: float) -> void:
	t += delta
	for r in rings:
		r[1] += delta
	rings = rings.filter(func(r): return r[1] < RING_LIFE)
	queue_redraw()


func _unhandled_input(event: InputEvent) -> void:
	# Touches arrive as mouse clicks too (Godot's default), so this covers the phone and the desktop.
	if event is InputEventMouseButton and event.pressed:
		rings.append([event.position, 0.0])
		print("tap at ", event.position.round())


func _draw() -> void:
	var size := get_viewport_rect().size
	var c := size / 2.0
	var unit := minf(size.x, size.y)
	for i in 14:
		var a := t * 0.5 + TAU * i / 14.0
		var p := c + Vector2(cos(a) * 1.5, sin(a)) * unit * 0.36
		draw_circle(p, unit * (0.012 + 0.006 * sin(t * 2.0 + i)), WARM.lerp(GOLD, i / 13.0))
	for r in rings:
		var k: float = r[1] / RING_LIFE
		draw_arc(r[0], unit * (0.05 + 0.4 * k), 0.0, TAU, 64, Color(GOLD, 1.0 - k), 2.0 + 8.0 * (1.0 - k), true)

	var font := ThemeDB.fallback_font
	var big := int(unit * 0.075)
	var small := int(unit * 0.034)
	draw_string(font, Vector2(0, c.y - big * 0.1), "Made on Windows.", HORIZONTAL_ALIGNMENT_CENTER, size.x, big,
			Color.WHITE)
	draw_string(font, Vector2(0, c.y + big * 1.05), "Running on iPhone.", HORIZONTAL_ALIGNMENT_CENTER, size.x, big,
			GOLD)
	var line := "%s  ·  %d fps  ·  tap anywhere" % [OS.get_model_name(), Engine.get_frames_per_second()]
	draw_string(font, Vector2(0, size.y - small * 1.6), line, HORIZONTAL_ALIGNMENT_CENTER, size.x, small,
			Color(1, 1, 1, 0.55))
