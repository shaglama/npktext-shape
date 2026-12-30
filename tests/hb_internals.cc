// Doors to some inner parts of HarfBuzz, for the drivers of the tests.
#include "hb.hh"
#include "hb-buffer.hh"
#include "hb-unicode.hh"
#include "hb-ot-layout.hh"
#include "hb-draw.hh"
#include "hb-paint.hh"
#include "hb-font.hh"
#include "hb-ot-face.hh"
#include "hb-ot-cmap-table.hh"
#include "hb-ot-hmtx-table.hh"
#include "hb-ot-kern-table.hh"
#include "hb-ot-shaper-arabic-table.hh"
#include "hb-ot-shaper-indic.hh"
#include "hb-ot-shaper-indic-machine.hh"
#include "hb-ot-shaper-khmer-machine.hh"
#include "hb-ot-shaper-myanmar-machine.hh"
#include "hb-ot-shaper-use-machine.hh"
#include "hb-ot-shaper-use-table.hh"

#define DOOR extern "C" __attribute__ ((visibility ("default")))
#pragma GCC diagnostic ignored "-Wmissing-declarations"

// Runs a program of edits on a buffer, the same as tests/wp02_buffer.npk does. `code` begins with the cluster level, the flags and the number of
// characters, and has a character and a cluster for each. Then come steps of four words: what to do, and three numbers that are brought into range by
// the state of the buffer. Writes glyph, cluster and flags of each glyph after `ok`, len and what is left of the work, and gives the number of words.
DOOR int
hbx_buffer (const uint32_t *code, unsigned words, uint32_t *out, unsigned most)
{
  hb_buffer_t *b = hb_buffer_create ();
  b->cluster_level = (hb_buffer_cluster_level_t) code[0];
  b->flags = (hb_buffer_flags_t) (code[1] & 4 ? HB_BUFFER_FLAG_PRODUCE_UNSAFE_TO_CONCAT : 0);
  unsigned n = code[2], at = 3;
  for (unsigned i = 0; i < n; i++, at += 2)
    b->add (code[at], code[at + 1]);
  b->enter ();
  b->clear_output ();
  for (; at + 4 <= words && b->successful; at += 4)
  {
    unsigned x = code[at + 1], y = code[at + 2], z = code[at + 3], left = b->len - b->idx;
    unsigned lo = x % (b->len + 1), hi = lo + y % (b->len - lo + 1);
    unsigned olo = x % (b->out_len + 1), ohi = olo + y % (b->out_len - olo + 1);
    bool on = b->have_output;
    switch (code[at])
    {
      case 0: if (!on) b->clear_output (); break;
      case 1: if (left) (void) b->next_glyph (); break;
      case 2: (void) b->next_glyphs (x % (left + 1)); break;
      case 3: if (on && left) (void) b->replace_glyph (y); break;
      case 4: if (on && left) { uint32_t g = y; (void) b->replace_glyphs (1 + x % left, 1, &g); } break;
      case 5: if (on && left) (void) b->output_glyph (y); break;
      case 6: if (on && left) (void) b->copy_glyph (); break;
      case 7: if (on && left) b->skip_glyph (); break;
      case 8: if (on && left) b->delete_glyph (); break;
      case 9: (void) b->move_to (x % ((on ? b->out_len + left : b->len) + 1)); break;
      case 10: if (lo >= b->idx || !on) b->merge_clusters (lo, hi); break;
      case 11: if (on) b->merge_out_clusters (olo, ohi); break;
      case 12: if (lo >= b->idx || !on) b->unsafe_to_break (lo, hi); break;
      case 13: if (lo >= b->idx || !on) b->unsafe_to_concat (lo, hi); break;
      case 14: if (on) b->unsafe_to_break_from_outbuffer (olo, b->idx + z % (left + 1)); break;
      case 15: if (on) b->unsafe_to_concat_from_outbuffer (olo, b->idx + z % (left + 1)); break;
      case 16: if (on) (void) b->sync (); break;
      case 17: if (!on) b->reverse (); break;
      case 18: if (!on) b->reverse_range (lo, hi); break;
      case 19: if (!on) b->reverse_clusters (); break;
      case 20: b->set_masks (z, 0xFF00, x % 40, y % 5 ? y % 60 : (unsigned) -1); break;
      case 21: if (lo >= b->idx || !on) b->merge_grapheme_clusters (lo, hi); break;
      case 22: if (on) b->merge_out_grapheme_clusters (olo, ohi); break;
      case 23: if (!on) { b->clear_positions (); b->delete_glyphs_inplace ([] (const hb_glyph_info_t *i) { return i->codepoint % 5 == 0; }); b->have_positions = false; b->idx = 0; } break;
      default: break;
    }
  }
  if (b->have_output) (void) b->sync ();
  unsigned used = 0;
  out[used++] = b->successful;
  out[used++] = b->len;
  out[used++] = b->max_ops < 0 ? 0 : (uint32_t) b->max_ops;
  for (unsigned i = 0; i < b->len && used + 3 <= most; i++)
  {
    out[used++] = b->info[i].codepoint;
    out[used++] = b->info[i].cluster;
    out[used++] = b->info[i].mask;
  }
  hb_buffer_destroy (b);
  return used;
}

// Everything about a character: general category, how it joins as the table has it (7: not there), combining class, the one for sorting, whether it is a
// picture, isn't drawn, or selects a variation, the script, what it decomposes to, its Indic category and position, and its USE category.
DOOR void
hbx_character (uint32_t c, uint32_t *out)
{
  hb_unicode_funcs_t *u = hb_unicode_funcs_get_default ();
  hb_codepoint_t a = 0, b = 0;
  if (!u->decompose (c, &a, &b)) a = 0;
  uint32_t all[] = {(uint32_t) u->general_category (c), joining_type (c), (uint32_t) u->combining_class (c), u->modified_combining_class (c),
                    (uint32_t) _hb_unicode_is_emoji_Extended_Pictographic (c), (uint32_t) u->is_default_ignorable (c),
                    (uint32_t) u->is_variation_selector (c), (uint32_t) u->script (c), a, b, hb_indic_get_categories (c), hb_use_get_category (c)};
  for (uint32_t v : all) *out++ = v;
}

DOOR uint32_t
hbx_compose (uint32_t a, uint32_t b)
{
  hb_codepoint_t ab = 0;
  return hb_unicode_funcs_get_default ()->compose (a, b, &ab) ? ab : 0;
}

// The syllables of texts that are given as categories: `lengths` has the length of each of `count` texts, which follow one another in `categories`. Writes
// for every character the kind of its syllable, and 16 more for the first of a syllable.
DOOR void
hbx_syllables (int machine, const uint8_t *categories, const uint32_t *lengths, unsigned count, uint8_t *out)
{
  hb_buffer_t *b = hb_buffer_create ();
  for (unsigned i = 0; i < count; i++)
  {
    hb_buffer_clear_contents (b);
    for (unsigned k = 0; k < lengths[i]; k++) b->add (0, k);
    b->enter ();
    for (unsigned k = 0; k < lengths[i]; k++) b->info[k].ot_shaper_var_u8_category () = categories[k];
    switch (machine)
    {
      case 0: find_syllables_indic (b); break;
      case 1: find_syllables_use (b); break;
      case 2: find_syllables_myanmar (b); break;
      default: find_syllables_khmer (b); break;
    }
    unsigned before = 0;
    for (unsigned k = 0; k < lengths[i]; k++)
    {
      unsigned s = b->info[k].syllable ();
      *out++ = (s & 15) | (s == before ? 0 : 16);
      before = s;
    }
    categories += lengths[i];
  }
  hb_buffer_destroy (b);
}

// The glyph of every character, 0 for none.
DOOR void
hbx_nominal_glyphs (hb_font_t *font, uint32_t *out)
{
  for (hb_codepoint_t c = 0; c < 0x110000; c++)
    if (!hb_font_get_nominal_glyph (font, c, &out[c])) out[c] = 0;
}

// Advance and left side bearing of the first `count` glyphs, as the tables have them.
DOOR void
hbx_metrics (hb_font_t *font, unsigned count, int32_t *out)
{
  const auto &hmtx = *font->face->table.hmtx;
  for (unsigned g = 0; g < count; g++)
  {
    int lsb;
    hmtx.get_leading_bearing_without_var_unscaled (g, &lsb);
    *out++ = hmtx.get_advance_without_var_unscaled (g);
    *out++ = lsb;
  }
}

// What horizontal kerning without GPOS says about pairs of glyphs.
DOOR void
hbx_kerning (hb_font_t *font, const uint32_t *pairs, unsigned count, int32_t *out)
{
  for (unsigned i = 0; i < count; i++)
    out[i] = font->face->table.kern->table->get_h_kerning (pairs[2 * i], pairs[2 * i + 1]);
}

// The outline of a glyph: for each command its number (move, line, quadratic, cubic, close), and six coordinates, both controls and the end, in font units.
struct recorder_t { float *out; unsigned used, most; bool tidy; };
static void
record (void *data, float op, float a, float b, float c, float d, float x, float y)
{
  recorder_t *r = (recorder_t *) data;
  if (r->used + 7 <= r->most)
  {
    float all[] = {op, a, b, c, d, x, y};
    memcpy (r->out + r->used, all, sizeof (all));
  }
  r->used += 7;
}
static void move_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float x, float y, void *) { record (d, 0, 0, 0, 0, 0, x, y); }
static void line_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float x, float y, void *) { record (d, 1, 0, 0, 0, 0, x, y); }
static void quad_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float a, float b, float x, float y, void *) { record (d, 2, a, b, 0, 0, x, y); }
static void cubic_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float a, float b, float c, float e, float x, float y, void *) { record (d, 3, a, b, c, e, x, y); }
static bool same_place (float a, float b) { return floorf (a * 64 + .5f) == floorf (b * 64 + .5f); }
static void close_path (hb_draw_funcs_t *, void *d, hb_draw_state_t *s, void *)
{
  recorder_t *r = (recorder_t *) d;
  // HarfBuzz ends a contour of a PostScript glyph with a line when it isn't back at its beginning, however little is missing.
  const float *last = r->out + r->used - 7;
  if (r->tidy && r->used >= 16 && r->used <= r->most && last[0] == 1 && same_place (last[-2], last[5]) && same_place (last[-1], last[6])) r->used -= 7;
  record (d, 4, 0, 0, 0, 0, s->path_start_x, s->path_start_y);
}

// Of `count` glyphs from `first` on: how many commands each has, 0 for one that isn't drawn, a 0, and seven numbers for each command. `kinds` says of every
// number what it is: 0 a count, 1 the 0, 2 the number of a command, 3 a coordinate. With `tidy` a contour isn't
// closed by a line that is shorter than 1/64. Gives how many numbers there are, which may be more than `most`.
DOOR unsigned
hbx_outlines (hb_font_t *font, unsigned first, unsigned count, bool tidy, float *out, uint8_t *kinds, unsigned most)
{
  static hb_draw_funcs_t *funcs;
  if (!funcs)
  {
    funcs = hb_draw_funcs_create ();
    hb_draw_funcs_set_move_to_func (funcs, move_to, nullptr, nullptr);
    hb_draw_funcs_set_line_to_func (funcs, line_to, nullptr, nullptr);
    hb_draw_funcs_set_quadratic_to_func (funcs, quad_to, nullptr, nullptr);
    hb_draw_funcs_set_cubic_to_func (funcs, cubic_to, nullptr, nullptr);
    hb_draw_funcs_set_close_path_func (funcs, close_path, nullptr, nullptr);
  }
  recorder_t r = {out, 0, most, tidy};
  for (unsigned g = first; g < first + count; g++)
  {
    unsigned head = r.used;
    r.used += 2;
    if (!hb_font_draw_glyph_or_fail (font, g, funcs, &r)) r.used = head + 2;
    unsigned n = r.used - head - 2;
    if (r.used > most) continue;
    out[head] = n / 7;
    out[head + 1] = 0;
    kinds[head] = 0;
    kinds[head + 1] = 1;
    for (unsigned k = 0; k < n; k++) kinds[head + 2 + k] = k % 7 ? 3 : 2;
  }
  return r.used;
}

// How a glyph with colours is painted. For each command fourteen numbers: what it is, in the order of PaintOp in outline_paint_sink.npk; the glyph; the
// colour with red in the highest byte, its alpha times that of the paint; whether it is the colour of the text; the offset of a stop; the number of stops; how
// a gradient goes on; the mode of a layer; and six numbers. Transforms that change nothing are left out.
struct paint_recorder_t { double *out; unsigned used, most; hb_vector_t<bool> skipped; };
static double *
paint_record (void *data, int op)
{
  static double nowhere[14];
  paint_recorder_t *r = (paint_recorder_t *) data;
  double *at = r->used + 14 <= r->most ? r->out + r->used : nowhere;
  memset (at, 0, 14 * sizeof (double));
  at[0] = op;
  r->used += 14;
  return at;
}
static void
paint_transform (hb_paint_funcs_t *, void *d, float xx, float yx, float xy, float yy, float dx, float dy, void *)
{
  bool plain = xx == 1 && yx == 0 && xy == 0 && yy == 1 && dx == 0 && dy == 0;
  ((paint_recorder_t *) d)->skipped.push (plain);
  if (plain) return;
  double *at = paint_record (d, 0);
  at[8] = xx; at[9] = yx; at[10] = xy; at[11] = yy; at[12] = dx; at[13] = dy;
}
static void paint_pop_transform (hb_paint_funcs_t *, void *d, void *) { if (!((paint_recorder_t *) d)->skipped.pop ()) paint_record (d, 1); }
static void paint_clip_glyph (hb_paint_funcs_t *, void *d, hb_codepoint_t glyph, hb_font_t *, void *) { paint_record (d, 2)[1] = glyph; }
static void
paint_clip_box (hb_paint_funcs_t *, void *d, float x0, float y0, float x1, float y1, void *)
{ double *at = paint_record (d, 3); at[8] = x0; at[9] = y0; at[10] = x1; at[11] = y1; }
static void paint_pop_clip (hb_paint_funcs_t *, void *d, void *) { paint_record (d, 4); }
static void paint_push_group (hb_paint_funcs_t *, void *d, hb_paint_composite_mode_t mode, void *) { paint_record (d, 5)[7] = mode; }
static void paint_pop_group (hb_paint_funcs_t *, void *d, hb_paint_composite_mode_t mode, void *) { paint_record (d, 6)[7] = mode; }
static void
paint_set_color (double *at, hb_bool_t text, hb_color_t c)
{
  at[2] = (double) ((unsigned) hb_color_get_red (c) << 24 | hb_color_get_green (c) << 16 | hb_color_get_blue (c) << 8 | hb_color_get_alpha (c));
  at[3] = text;
}
static void paint_color (hb_paint_funcs_t *, void *d, hb_bool_t text, hb_color_t c, void *) { paint_set_color (paint_record (d, 7), text, c); }
static double *
paint_gradient (void *d, int op, hb_color_line_t *line)
{
  double *at = paint_record (d, op);
  unsigned n = hb_color_line_get_color_stops (line, 0, nullptr, nullptr);
  at[5] = n;
  at[6] = hb_color_line_get_extend (line);
  for (unsigned i = 0; i < n; i++)
  {
    unsigned one = 1;
    hb_color_stop_t stop;
    hb_color_line_get_color_stops (line, i, &one, &stop);
    double *s = paint_record (d, 11);
    paint_set_color (s, stop.is_foreground, stop.color);
    s[4] = stop.offset;
  }
  return at;
}
static void
paint_linear (hb_paint_funcs_t *, void *d, hb_color_line_t *line, float x0, float y0, float x1, float y1, float x2, float y2, void *)
{ double *at = paint_gradient (d, 8, line); at[8] = x0; at[9] = y0; at[10] = x1; at[11] = y1; at[12] = x2; at[13] = y2; }
static void
paint_radial (hb_paint_funcs_t *, void *d, hb_color_line_t *line, float x0, float y0, float r0, float x1, float y1, float r1, void *)
{ double *at = paint_gradient (d, 9, line); at[8] = x0; at[9] = y0; at[10] = r0; at[11] = x1; at[12] = y1; at[13] = r1; }
static void
paint_sweep (hb_paint_funcs_t *, void *d, hb_color_line_t *line, float x0, float y0, float a0, float a1, void *)
{ double *at = paint_gradient (d, 10, line); at[8] = x0; at[9] = y0; at[10] = a0 / HB_PI; at[11] = a1 / HB_PI; }

DOOR unsigned
hbx_paint (hb_font_t *font, hb_codepoint_t glyph, unsigned palette, uint32_t text, double *out, unsigned most)
{
  static hb_paint_funcs_t *funcs;
  if (!funcs)
  {
    funcs = hb_paint_funcs_create ();
    hb_paint_funcs_set_push_transform_func (funcs, paint_transform, nullptr, nullptr);
    hb_paint_funcs_set_pop_transform_func (funcs, paint_pop_transform, nullptr, nullptr);
    hb_paint_funcs_set_push_clip_glyph_func (funcs, paint_clip_glyph, nullptr, nullptr);
    hb_paint_funcs_set_push_clip_rectangle_func (funcs, paint_clip_box, nullptr, nullptr);
    hb_paint_funcs_set_pop_clip_func (funcs, paint_pop_clip, nullptr, nullptr);
    hb_paint_funcs_set_push_group_for_func (funcs, paint_push_group, nullptr, nullptr);
    hb_paint_funcs_set_pop_group_func (funcs, paint_pop_group, nullptr, nullptr);
    hb_paint_funcs_set_color_func (funcs, paint_color, nullptr, nullptr);
    hb_paint_funcs_set_linear_gradient_func (funcs, paint_linear, nullptr, nullptr);
    hb_paint_funcs_set_radial_gradient_func (funcs, paint_radial, nullptr, nullptr);
    hb_paint_funcs_set_sweep_gradient_func (funcs, paint_sweep, nullptr, nullptr);
  }
  paint_recorder_t r = {out, 0, most, {}};
  hb_color_t color = HB_COLOR (text >> 8 & 255, text >> 16 & 255, text >> 24, text & 255);
  if (!hb_font_paint_glyph_or_fail (font, glyph, funcs, &r, palette, color)) return 0;
  return r.used / 14;
}
