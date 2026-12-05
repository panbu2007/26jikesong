# 塔菲动画关键姿势

每张图的左上、右上、左下、右下依次是预备、起势、主动作和回势。平静从睁眼开始，对应第 00、04、08、12 帧。托腮待机的四个姿势对应第 00、06、12、18 帧。`registration.json` 的 `eye_outlines` 标出各姿势的双眼，用于还原眼皮半睁时的轮廓和瞳光。其他表情收到指令时先显示主动作，四张画依次对应第 08、12、00、04 帧。

黑白动作原画由内置 ImageGen 绘制。三个手势沿用已定稿的彩色设定，笑和哭另参考原录屏里的表情，嘘沿用 donk 食指抵唇的参考。`registration.json` 记录每幅画在 128×64 画布上的取景、眼睛、嘴、镜片、衣领和手部落点。`layout` 每组三项依次为人物高度、横向偏移和下沿纵坐标。

[彩色设定和原提示词](../concepts/README.md) · [128×64 独立帧](../frames) · [动作版本对照](../../../preview/motion-comparison.gif)

## 公共提示词

```text
Use case: stylized-concept. Author a professional animation key-drawing sheet for ONE expressive anime emote of 永雏塔菲 (Taffy). FOUR drawings of the SAME girl, arranged in an exact, evenly spaced 2 by 2 grid on a solid PURE BLACK full-bleed background. Each quarter contains ONE fully isolated head-and-shoulders bust and the acting hands, with black clearance all around. Camera fixed, consistent head size in every cell, bust ends just below collar clasp, shoulders aligned to a common base. Treat this like 4 successive cels of one shot. No writing, borders, panel dividers, white rectangular fields, arrows, labels, lettering, symbols in the background, or speed lines. A faithful refined chibi. Model reference image 1 defines her identity: tapered pink bob and side flicks, long pointed center bang with heart-shaped hair glint, tiny ahoge, brass aviator goggles with two lenses on top, huge amber anime irises, collared little cape and bow clasp. Follow the narrow rounded proportions of the reference. Distill this EXACT cute character into exceptionally elegant Japanese 1-BIT INK SPRITE artwork for a short 64-pixel-tall display: black and WHITE only. Strong outer silhouette, WHITE areas define skin and light hair, a few broad BLACK shadow clusters behind the locks and under bangs, organized tapering line weight, connected eyelids, irises with one clear white glint, dark goggle lenses with a diagonal white glint and white rims, black cape with just two white lapel lines and round clasp. The expression and gesture are larger than clothing details. Pixel-art economy: no grey, no soft shading, no halftone dots, hatching, hair spaghetti, noise or elaborate decoration. The shape language should feel lovingly illustrated; avoid default grid icons. Make the performance feel physical: neck and shoulders counter-rotate, layered hair and ribbon follow through. Line thickness and design consistent in all four.
```

## 各表情的动作提示词

### 平静

[四格原画](idle.png)

```text
ACTION: a gentle, lively hello during an idle breathing loop. Top left, relaxed front 3/4 view, both eyes open, sleeve and right hand (viewer-left) at chest, tiny soft smile. Top right, notice someone and turn the head and upper body to viewer-left, her near shoulder rises and wrist lifts, lively side locks trail the turn. Bottom left, greet with one little open-palm wave beside her cheek and a friendly slow blink, leaning a little toward the viewer, hair and scarf bouncing. Bottom right, eyes reopen, wrist swings out and down while the head tilts gently back the other way, shoulders relax into the starting pose. Motion calmer than an excited expression, but every drawing must show a clear different chest/head/hand relationship. Image 2 is ink style only.
```

### 笑

[四格原画](smile.png)

```text
ACTION: a distinctive cascading laugh. In all panels retain the model's thick happy upturned crescent eyelids and playful broad SQUARED TEETH grin showing distinct two or three dark tooth separators, as in the third small recording reference. No tongue, no giant black open mouth. Top left: amused smirk, one shoulder raised, hands just below the chin. Top right: press both hands to her chest and hunch forward sharply to stifle a laugh, eyes pinching, bangs drop with the tilt. Bottom left: let the laugh burst out, head and shoulders recoil upward and back with a broad white grin and crescent eyes, little sleeves thrown outward, one hand lifted. Bottom right: rock forward to the opposite side still chuckling into one hand, shoulders recovering, side locks and bow swinging after the head. Exaggerated successive weight shifts, same girl in each. Second image is an ink style and size reference only.
```

### 生气

[四格原画](angry.png)

```text
ACTION: a little stamping tantrum shown from the chest up. Top left, defiant glare, pursed mouth, both small fists gathering at collar height. Top right, wind the whole torso to viewer-left, shoulders hunch, near fist cocked higher, eye and eyebrow angles sharpen. Bottom left, explode forward and to viewer-right in a protesting shout, both clenched fists punch UP beside the two cheeks, one higher than the other, side hair swings outward and lower bow trails. Bottom right, recoil to the left with puffed cheeks and a grumpy glare, fists drop to different heights. Make the hand, brows, torso and outer hair silhouette act together; no punching another person, just one chibi expressing frustration. Image 2 is the ink style.
```

### 哭

[四格原画](cry.png)

```text
ACTION: a complete sob, using the second image only for the expression (ignore its text). Top left: drawing breath, already teary, mouth a small quivering frown, elbows still low, shoulders rise and chin tucks. Top right: winding up, one little fist rises to the near cheek, eyebrows pinch, head dips and tilts 12 degrees toward our left, the two cheeks squash. Bottom left: the loud wail, head tips back to our right, eyes squeeze into bold crescents, mouth very open, two outlined white streams of tears spill below cheeks, both little fists reach eyes, ends of hair flare outward from this sharp swing. Bottom right: a softer after-sob, one hand wipes one cheek, shoulders sag and head settles nearer the starting direction, a tear is still visible. At every pose the silhouette from crown through shoulders moves believably; the change between poses must be obvious at thumbnail size. Keep hairstyle and costume exactly on model.
```

### 委屈

[四格原画](pout.png)

```text
ACTION: a reluctant pout and a huffy turn away. Top left, lips pursed, gaze sideways, one hand tugs the collar. Top right, draw shoulders up, cross the forearms high at the chest, turn face deliberately left, cheeks puff and eyebrows curve. Bottom left, stubborn exaggerated puffed cheek and tiny hooked pout mouth; chin UP and nose turned the opposite direction while arms stay tightly folded, a little hair and cape lift from the huff. Bottom right, shoulders deflate, peek sideways toward the viewer grudgingly, and start to loosen crossed arms. Same narrow bob, goggles and clasp. No tears. Image 2 is ink style only.
```

### 惊讶

[四格原画](surprise.png)

```text
ACTION: a genuine sudden startle. Top left, notices something ahead, head turned slightly, mouth just opening, hands low. Top right, sharp inward crouch, chin tucks, pupils shrink and hands spring toward the chest. Bottom left, shock! Head and torso recoil diagonally backward, brows high, huge round eyes with TINY pupils, dark O mouth, both open palms fly up beside the face; side locks and neck bow flare out after the move. Bottom right, leans forward again to get a closer look, elbows settle and one hand pauses by the cheek, mouth still a smaller O. Demonstrate clearly different silhouettes with aligned bust bases. Image 2 is ink style only.
```

### 喜欢

[四格原画](love.png)

```text
ACTION: delighted starry-eyed adoration. Top left, hands gathering near chest, shy eager smile, bright eyes. Top right, lean toward the viewer's left with rising shoulders, bring palms together and lift them toward the chin, expression lights up. Bottom left, delighted bouncing peak with both hands clasped UNDER the chin, chin raised, head tilted the other way, BOTH large dark irises each have a single strong WHITE STAR shaped catchlight, eyes and open smiling mouth clearly visible. No flying detached symbols. Bottom right, little bashful rebound, cheek leans into clasped hands, shoulders drop, star eyes soften. Keep the hero's big simple star pupils open and crisp. Image 2 is ink style only.
```

### 晕

[四格原画](dizzy.png)

```text
ACTION: reeling in a broad, woozy figure-eight. The two eyes feature large dark readable spiral pupils on white. Top left, catch her balance with one hand at her temple, head tilted a little to the viewer's right. Top right, head and shoulders tip strongly left, far shoulder rises, the outer hair and loose bow keep swinging toward the right, mouth wavers. Bottom left, sway back toward the right markedly, chin up, the free hand reaches sideways for balance, spirals still unmistakable. Bottom right, fold down and forward with chin tucked and one hand still pressed to her forehead, start to recover toward the opening pose. Preserve proportions and keep the full hair silhouette on each cel. Image 2 is the ink style.
```

### 眨眼

[四格原画](wink.png)

```text
ACTION: a playful conspiratorial wink. Top left, both eyes open, leaning in slightly, a mischievous smile, one right hand below collar. Top right, shoulder and elbow lift as she turns her head toward the viewer and brings her hand toward the corner of the mouth, bangs sweep sideways. Bottom left, the hero wink: ONE eye tightly closed into a bold curved lash and the OTHER eye open with a luminous catchlight, head distinctly tilted, a curled hand beside the smile, upper teeth visible. Bottom right, lean back out of the wink, closed eye half opens, wrist flicks away from the cheek and hair overshoots. Her face and shoulder turn are as visible as the wink. Image 2 is ink style only.
```

### 害羞

[四格原画](shy.png)

```text
ACTION: visibly flustered and peeking back out. Top left, soft smile while glancing aside, one hand catches her cape collar. Top right, shoulders pull up asymmetrically, duck her head toward the left shoulder, both fingers gather the collar as she blushes (two or three bold cheek ticks). Bottom left, shy peak: her head turned to the viewer's right, chin tucked low behind the raised collar and hands, looking upward through bangs with one large visible glint; rounded side locks swing across the cheek, expressive cheek shading. Bottom right, gingerly re-emerge, peek at us with a small crooked smile, one hand drops, shoulders slide apart. Avoid tears or angry brows. Image 2 is ink style only.
```

### 好

[四格原画](ok.png)

```text
ACTION: a jaunty assured OK from her OWN RIGHT hand on the viewer's LEFT. Top left: smiling head-on, right hand relaxing by the shoulder, palm partly open. Top right: dip the head and shift shoulder, bend elbow to bring the hand UP beside her cheek as the thumb and index begin to curl. Bottom left: definitive 👌. Reproduce the approved first color model's exact acting pose: palm forward, tip of THUMB TOUCHES tip of INDEX finger, forming a generously sized CLOSED white ring around a pure BLACK hole; middle, ring and pinky extended separately with three unmistakable tips and gaps. Put the ring beside cheek against black. A confident nod, eyes lit. Bottom right: a small follow-through nod to the other side, continuing the EXACT closed OK sign as her elbow starts to lower and hair swings. Hand nearly half face height for a screen. NO peace sign or thumbs-up. Keep ring contact thick enough for native pixels. Image 2 is line style only.
```

### 敬礼

[四格原画](salute.png)

```text
ACTION: her own RIGHT hand comes from her shoulder on the viewer's LEFT to execute a brisk military salute, following reference image 1. Top left: attentive ready pose, both amber eyes forward, shoulders lowered; RIGHT elbow flexed, hand gathered beside chest well below cheek. Top right: she anticipates and leans slightly forward, head dips, right shoulder comes up first, straight joined fingers sweep diagonally outward beside her cheek. Bottom left: SALUTE KEY POSE, chin lifted smartly, chest straight, four straight fingers TOGETHER in one diagonal blade with index touching her right brow, elbow flares out to the viewer's left, hand visibly attached to sleeve; eye under hand still readable. Follow the model's salute precisely. Bottom right: little nod/recoil while saluting, head tips a few degrees towards the hand, proud small smile, elbow settling and tips of hair still swinging. Other arm quiet and low. Look for an obvious swept arc between low hand and brow, changes in shoulder height, head angle and outer silhouette on every drawing. No extra floating hands or fingers.
```

### 嘘

[四格原画](shush.png)

```text
ACTION: donk's iconic shush, performed by the girl from color reference 1. Second image defines ink style; third reference defines the shushing posture only. Across these four cels: top left, the confident quiet girl leans slightly back, chin up, hand low at sternum, index already extended from folded fist. Top right, leaning FORWARD, her shoulder rolls and raises her own right forearm from lower viewer-left towards the CENTER of her face. Bottom left, hero pose from reference 1 and 3: confrontational but controlled half-lidded eye contact, chin lifted, a SINGLE straight index finger VERTICAL touching the center of the CLOSED mouth just below the nose, with a lip stroke on each side; other fingers folded, connected hand and cuff beneath chin. Bottom right, maintaining the single finger on the lips, lean a little closer and tip head to one side, hair and sleeve following, then begin easing the elbow down. Do not smile or point toward the viewer. Make the leaning head and shoulder change as clear as the rising finger.
```

### 托腮待机

[四格原画](standby.png) · [原尺寸动画](../../../preview/standby.gif)

```text
ACTION: a quiet, repeatable waiting-at-her-desk animation. Reference image 1 is the color character model, image 2 is the black-and-white series' exact line style, symbols and head proportions. Draw FOUR successive key poses of the SAME action with a fixed camera and the same apparent head size. Taffy supports her own RIGHT cheek on her curled right hand (the viewer's LEFT) the entire time. The cuff and bent forearm under her cheek must be clearly visible in every panel. Her other arm rests low. TOP LEFT A, awake and resting: big open eyes looking slightly sideways, relaxed small closed mouth, chin rather high, cheek touching her knuckles. TOP RIGHT B, a sleepy inhale: shoulder rises a little, eyes half-lidded, her weight begins shifting over the planted elbow, the head and goggles tip noticeably toward the supporting hand. BOTTOM LEFT C, a little dozing nod: both eyelids fully CLOSED as clean shallow dark curved strokes, chin dipped, the cheek compresses onto the knuckles; hair locks swing inward and collar settles farther down. BOTTOM RIGHT D, she blinks herself awake: eyes reopening and looking back out, chin lifts and shoulders uncurl, goggles settle toward level, tips of her hair have a small follow-through, fingers relax against the cheek, recover naturally towards A. Distinguish anticipation, deepest dip, and recovery by the whole torso/neck silhouette; head tilt of about 14 degrees in C is visible across a room. Hand supports cheek without covering eyes or mouth. Keep all figures inside their own quadrant with ample black gutters, round goggles with one diagonal glint, the solid black heart and small dot just below lenses, full crown tuft, chibi cape with white lapels and round clasp. Quiet expression in every drawing. No waving, hand signs, letters, sleep symbols, sweat, tears, desk surface, furniture, props, caption, border or motion lines.
```
