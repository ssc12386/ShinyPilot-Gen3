-- gba-agent Lua bridge for VBA-RR (Lua 5.1).
-- READ-ONLY with respect to game memory: this script never calls memory.write*.
-- It only reads memory, sets joypad input, advances frames and uses savestates.
--
-- IPC (files under %LOCALAPPDATA%\gba-agent\ipc, ASCII path on purpose: VBA-RR's
-- Lua io cannot open paths containing CJK characters):
--   cmd.txt    written by Python (atomically via rename): "<id> <VERB> args..."
--   resp.txt   written here (atomically):                  "<id> OK|ERR\n<payload>"
--   status.txt telemetry every 30 frames
-- Press F6 in the emulator at any time to abort the running command and release keys.

local BASE = os.getenv("GBA_AGENT_IPC_BASE") or ((os.getenv("LOCALAPPDATA") or "C:") .. "\\shiny-pilot-frlg-us")
local IPC = BASE .. "\\ipc\\"
local CMD, RESP, RESP_TMP = IPC .. "cmd.txt", IPC .. "resp.txt", IPC .. "resp.tmp"
local STATUS = IPC .. "status.txt"
local LOGF = BASE .. "\\lua_log.txt"
local INSTANCE = IPC .. 'bridge_instance.txt'
local PROGRESS = IPC .. 'progress.txt'
local command_id = ''
do
  local f = io.open(INSTANCE, 'w')
  if f then f:write(tostring(os.time()) .. ':' .. tostring(emu.framecount()) .. ':' .. tostring({})); f:close() end
end

local TWO32 = 4294967296
local rng_addr = nil
local held = {}
local passive = false
local last_seed, frame_adv, base_index, base_seed = nil, 0, nil, nil
local cur_index = nil
local aborted = false
local overlay = "gba-agent bridge ready"

local function log(msg)
  local f = io.open(LOGF, "a")
  if f then f:write(os.date("%H:%M:%S ") .. msg .. "\n"); f:close() end
end

local function u8(a) return memory.readbyte(a) % 256 end
local function u16(a) return u8(a) + u8(a + 1) * 256 end
local function u32(a) return u16(a) + u16(a + 2) * 65536 end

local function mul32(a, b)
  local ah, al = math.floor(a / 65536), a % 65536
  local bh, bl = math.floor(b / 65536), b % 65536
  return (((ah * bl + al * bh) % 65536) * 65536 + al * bl) % TWO32
end
local function lc_next(s) return (mul32(s, 0x41C64E6D) + 0x6073) % TWO32 end

local function seed()
  if not rng_addr then return nil end
  return u32(rng_addr)
end

-- number of LCRNG steps from a to b, or nil if more than maxn
local function steps(a, b, maxn)
  local s = a
  for n = 0, maxn do
    if s == b then return n end
    s = lc_next(s)
  end
  return nil
end

local KEYS = {A = "A", B = "B", L = "L", R = "R", START = "start", SELECT = "select",
              UP = "up", DOWN = "down", LEFT = "left", RIGHT = "right"}

local function apply_input()
  local t = {}
  for k, v in pairs(held) do if v then t[k] = true end end
  joypad.set(1, t)
end

-- Keep F6 responsive every frame. On long runs, poll the disk flag
-- every 24 frames and again before the target press.
local function check_abort(keys_only)
  local ok, inp = pcall(input.get)
  if ok and inp and inp.F6 then aborted = true end
  if keys_only then return aborted end
  local f = io.open(IPC .. "abort.txt", "r")     -- written by Python to cancel a long command
  if f then f:close(); os.remove(IPC .. "abort.txt"); aborted = true end
  return aborted
end

local function cancelled(i, count)
  return check_abort(count > 600 and i % 24 ~= 0 and i < count - 1)
end

-- Advance exactly one frame with the current held keys, tracking RNG.
local function step()
  if not passive then apply_input() end
  emu.frameadvance()
  local s = seed()
  if s and last_seed then
    frame_adv = steps(last_seed, s, 400) or -1
    if cur_index and frame_adv >= 0 then cur_index = cur_index + frame_adv
    elseif frame_adv < 0 then cur_index = nil end
  end
  last_seed = s
end

local function hex8(v) return string.format("%08X", v) end

local function write_resp(id, ok, payload)
  local f = io.open(RESP_TMP, "w")
  f:write(id .. " " .. (ok and "OK" or "ERR") .. "\n" .. (payload or ""))
  f:close()
  os.remove(RESP)
  os.rename(RESP_TMP, RESP)
end

local function read_hex(addr, len)
  local parts = {}
  for i = 0, len - 1 do parts[#parts + 1] = string.format("%02X", u8(addr + i)) end
  return table.concat(parts)
end

local function dump(addr, len, path)
  local f = io.open(path, "wb")
  if not f then return false end
  local chunk = {}
  for i = 0, len - 1 do
    chunk[#chunk + 1] = string.char(u8(addr + i))
    if #chunk >= 4096 then f:write(table.concat(chunk)); chunk = {} end
  end
  f:write(table.concat(chunk))
  f:close()
  return true
end

local function parse_inputs(spec)
  -- "A:2,_:10,DOWN:1" -> list of {key|nil, frames}
  local list = {}
  for item in string.gmatch(spec, "[^,]+") do
    local k, n = string.match(item, "^([%w_]+):(%d+)$")
    if not k then return nil end
    list[#list + 1] = {k ~= "_" and KEYS[k] or nil, tonumber(n), k}
  end
  return list
end

local handlers = {}
-- Commands following FLOW may resume a verified disk state from this exact
-- starting slot. No changing RAM, predicted seed or absolute button timings.
local flow
local function exists(path)
  local f = io.open(path, "rb")
  if not f then return false end
  f:close()
  return true
end

handlers.FLOW = function(a)
  flow = nil
  local f = io.open(IPC .. "flow005.txt", "r")
  if not f then return true, "resume=0" end
  local slot, prefix, every, origin, pos, expected, token =
      f:read("*l"), f:read("*l"), tonumber(f:read("*l")), tonumber(f:read("*l")),
      tonumber(f:read("*l")), f:read("*l"), f:read("*l")
  f:close()
  local start = 0
  if pos > 0 and exists(slot) then
    local backup, frm = savestate.create(), emu.framecount()
    savestate.save(backup)
    local ok = pcall(savestate.load, savestate.create(12))
    if ok and seed() == tonumber(expected,16) and emu.framecount() == frm + pos then
      start = pos
    else
      savestate.load(backup)
      every = 0
    end
    os.remove(slot)
    last_seed = seed()
    cur_index = nil
  end
  flow = {start=start, slot=slot, prefix=prefix, every=every, origin=origin,
          request=token ~= "" and (IPC .. token .. ".hold") or nil,
          ack=IPC .. token .. ".parked"}
  return true, "resume=" .. start
end

local function flow_tick(i)
  local q = flow
  if not q then return true end
  if q.request and i % 48 == 0 and exists(q.request) then
    local st, before, frm = savestate.create(), seed(), emu.framecount()
    savestate.save(st)
    local ack = io.open(q.ack, "w")
    if not ack then return false end
    ack:write(tostring(i)); ack:close()
    -- VBA advances one frame when it unpauses. Rewind that frame before
    -- returning to the interrupted command, including at the target itself.
    repeat
      emu.pause()
      savestate.load(st)
    until not exists(q.request)
    os.remove(q.ack)
    if before ~= seed() or frm ~= emu.framecount() then return false end
  end
  local n = q.origin + i
  if q.every > 0 and n > 0 and n % q.every == 0 and i > q.start then
    if exists(q.slot) then
      q.every = 0
    else
      local ok = pcall(savestate.save, savestate.create(12))
      local path = q.prefix .. n .. "-" .. hex8(seed()) .. ".part"
      if not ok or not os.rename(q.slot, path) then q.every = 0 end
    end
  end
  return true
end




handlers.RESTARTGAME = function()
  local tr = {}
  held = {A=true, B=true, start=true, select=true}
  for i=1,28 do
    step()
    local s=seed()
    tr[#tr+1]=hex8(s)
    if s==0 or i>=6 then held={} end
  end
  held={}
  apply_input()
  return true,"trace=" .. table.concat(tr,",")
end

handlers.PING = function() return true, "pong" end

handlers.INFO = function()
  local code = ""
  for i = 0, 3 do code = code .. string.char(u8(0x080000AC + i)) end
  local p = {"code=" .. code, "version=" .. u8(0x080000BC), "frame=" .. emu.framecount(),
             "lag=" .. emu.lagcount()}
  if rng_addr then p[#p + 1] = "rng_addr=" .. hex8(rng_addr); p[#p + 1] = "seed=" .. hex8(seed()) end
  return true, table.concat(p, "\n")
end

handlers.READ = function(a)
  return true, read_hex(tonumber(a[1], 16), tonumber(a[2]))
end

handlers.DUMP = function(a)
  return dump(tonumber(a[1], 16), tonumber(a[2]), a[3]), ""
end

handlers.SETRNG = function(a)
  rng_addr = tonumber(a[1], 16); last_seed = seed()
  return true, "seed=" .. hex8(last_seed)
end

handlers.SEED = function()
  local s = seed()
  if not s then return false, "rng address unknown" end
  return true, "seed=" .. hex8(s) .. "\nframe=" .. emu.framecount() .. "\nindex=" .. tostring(cur_index)
end

-- FRAMES n [trace]: advance n frames with current held keys
handlers.FRAMES = function(a)
  local n, trace = tonumber(a[1]), a[2] == "trace"
  local tr = {}
  for i = 1, n do
    if cancelled(i-1, n) then return false, "aborted" end
    step()
    if trace and last_seed then tr[#tr + 1] = hex8(last_seed) end
    if i % 3000 == 0 then
      local f = io.open(PROGRESS, 'w')
      if f then f:write(command_id .. ' ' .. i .. ' ' .. n); f:close() end
    end
  end
  return true, "seed=" .. (last_seed and hex8(last_seed) or "-") .. "\nframe=" .. emu.framecount() ..
               (trace and ("\ntrace=" .. table.concat(tr, ",")) or "")
end

-- INPUTS spec [trace]: e.g. "START:2,_:30,DOWN:2"
handlers.INPUTS = function(a)
  local list = parse_inputs(a[1])
  if not list then return false, "bad spec" end
  local tr = {}
  for _, it in ipairs(list) do
    held = {}
    if it[1] then held[it[1]] = true end
    for i = 1, it[2] do
      if check_abort() then held = {}; return false, "aborted" end
      step()
      if a[2] == "trace" and last_seed then tr[#tr + 1] = hex8(last_seed) end
    end
  end
  held = {}
  apply_input()
  return true, "seed=" .. (last_seed and hex8(last_seed) or "-") .. "\nframe=" .. emu.framecount() ..
               (a[2] == "trace" and ("\ntrace=" .. table.concat(tr, ",")) or "")
end

-- During an IV probe the player's original menu is always slot 2.
-- A cancellation between WATCH/REEL and the normal rewind must also
-- return input there, never on the temporary battle screen.
local probing_iv = false
handlers.IVBEGIN = function() probing_iv = true; return true, "" end
handlers.IVEND = function()
  held = {}; apply_input()
  if probing_iv then
    savestate.load(savestate.create(2))
    last_seed = seed(); cur_index = nil
    probing_iv = false
  end
  return true, ""
end
handlers.RELEASE = function()
  if probing_iv then return handlers.IVEND() end
  held = {}; apply_input(); return true, ""
end

handlers.SAVE = function(a) savestate.save(savestate.create(tonumber(a[1]))); return true, "" end
handlers.LOAD = function(a)
  savestate.load(savestate.create(tonumber(a[1])))
  last_seed = seed(); cur_index = nil
  return true, "seed=" .. (last_seed and hex8(last_seed) or "-") .. "\nframe=" .. emu.framecount()
end

-- MSAVE name / MLOAD name: savestates kept in memory (no file, no slot limit),
-- used as checkpoints by the TID/SID search. They only hold emulator state.
local mem_states = {}
handlers.MSAVE = function(a)
  local s = savestate.create()
  savestate.save(s)
  mem_states[a[1]] = s
  return true, "frame=" .. emu.framecount()
end
handlers.MLOAD = function(a)
  local s = mem_states[a[1]]
  if not s then return false, "no memory state " .. tostring(a[1]) end
  savestate.load(s)
  last_seed = seed(); cur_index = nil
  return true, "seed=" .. (last_seed and hex8(last_seed) or "-") .. "\nframe=" .. emu.framecount()
end

-- TIDSCAN cb2_addr naming_cb2 target maxk [press_key]
-- The memory state "roll" must hold the naming screen with the cursor on OK.
-- For k = 1..maxk: load roll, advance one idle frame, save roll, press the key
-- for one frame, run until the screen callback leaves the naming screen and
-- note the RNG reseed value (= TID, the only RNG state below 0x10000 seen).
-- Stops when TID == target (roll then holds the state to press from) or after
-- maxk tries. Reports the count of tries and the last TID. Inputs only.
--
-- TIDSCAN target maxk lo hi
-- The current emulator state must be the naming screen with the cursor on OK.
-- For each frame k = 0..maxk-1 from here: read Timer1; the TID a press now would
-- give is Timer1 + d, where d (the cycles the exit fade takes) lies in a measured
-- window. Only when target - Timer1 falls in [lo, hi] is the press actually
-- tried: save, press A for one frame, run until the RNG is reseeded (the only
-- state below 0x10000 = the TID), note d, load back. Then one idle frame.
-- On a hit the emulator is left at the state to press from. Inputs only.
local TM1 = 0x04000104
local function in_window(x, lo, hi)
  if lo <= hi then return x >= lo and x <= hi end
  return x >= lo or x <= hi
end
-- VBA-RR savestates do not keep Timer1's exact phase, so a press made from a
-- loaded state can give another TID than the same press made without the load.
-- Every test therefore starts from a loaded state: "load anchor slot, run j
-- idle frames, press A". The anchor is a file slot, re-made every 16 frames
-- (save, then load it back). A hit is reported as (slot, j) and is replayed
-- exactly the same way: LOAD slot ; FRAMES j ; INPUTS A:1.
-- Usage: TIDSCAN target maxk lo hi slot
local function idle(n) for i = 1, n do joypad.set(1, {}); emu.frameadvance() end end

-- The one way a TID is ever tested or committed: load the anchor, run j idle
-- frames, hold A one frame, run until the RNG is reseeded. Returns the TID.
-- (Results from a loaded state jitter by a few counts with the emulator's
-- history, so the scan and the commit must use this same path.)
local function press_test(anchor, j)
  savestate.load(anchor)
  idle(j)
  joypad.set(1, {A = true}); emu.frameadvance()
  for i = 1, 40 do
    joypad.set(1, {}); emu.frameadvance()
    local s = seed()
    if s and s < 65536 then return s end
  end
  return -1
end

-- IDLE n: n frames with no buttons, without the per-frame RNG bookkeeping
-- of FRAMES (much faster for long waits). Reports progress.
handlers.IDLE = function(a)
  local n = tonumber(a[1])
  local neutral = {}
  local from = flow and flow.start or 0
  for i = from + 1, n do
    if flow and not flow_tick(i-1) then return false, "pause restore failed" end
    if n > 600 and cancelled(i-1, n) then return false, "aborted" end
    joypad.set(1, neutral); emu.frameadvance()
    if i % 600 == 0 then
      local f = io.open(PROGRESS, 'w')
      if f then f:write(command_id .. ' ' .. i .. ' ' .. n); f:close() end
    end
  end
  last_seed = seed(); cur_index = nil; held = {}
  return true, "frame=" .. emu.framecount()
end

-- TIDPRESS slot j: commit (or re-test) one press; the game continues after it.
handlers.TIDPRESS = function(a)
  local tid = press_test(savestate.create(tonumber(a[1])), tonumber(a[2]))
  last_seed = seed(); held = {}
  return true, "tid=" .. tid
end

-- TIDMAP n slot path: like TIDSCAN but tests every frame and records the fade
-- delay d = TID - Timer1(press frame) for k = 0..n-1 as u16 into path
-- (65535 = no reseed seen). Used to build the per-frame prediction table.
handlers.TIDMAP = function(a)
  local n, path = tonumber(a[1]), a[3]
  local anchor = savestate.create(tonumber(a[2]))
  local f = io.open(path, "wb")
  if not f then return false, "cannot open " .. tostring(path) end
  savestate.save(anchor); savestate.load(anchor)
  local j = 0
  for k = 0, n - 1 do
    if k % 200 == 0 then
      if check_abort() then f:close(); return false, "aborted" end
      local pf = io.open(PROGRESS, 'w')
      if pf then pf:write(command_id .. ' ' .. k .. ' ' .. n); pf:close() end
    end
    local t = u16(TM1)
    local tid = press_test(anchor, j)
    local d = tid >= 0 and (tid - t) % 65536 or 65535
    f:write(string.char(d % 256, math.floor(d / 256)))
    savestate.load(anchor)
    idle(j + 1)
    j = j + 1
    if j == 16 then savestate.save(anchor); savestate.load(anchor); j = 0 end
  end
  f:close()
  last_seed = seed(); held = {}
  return true, "n=" .. n
end

-- Near misses: TIDSCAN target maxk lo hi slot near retries
-- Repeating the same press (same anchor, same j) gives TIDs a few counts
-- apart (measured: 6-8 different values within about +-16). So a press that
-- lands within `near` of the target is pressed again up to `retries` times:
-- one of them is often exactly the target (about 6x fewer frames to test).
handlers.TIDSCAN = function(a)
  local target, maxk, lo, hi = tonumber(a[1]), tonumber(a[2]), tonumber(a[3]), tonumber(a[4])
  local anchor = savestate.create(tonumber(a[5]))
  local near, retries = tonumber(a[6] or "0"), tonumber(a[7] or "0")
  local tries, dmin, dmax, last = 0, 99999, -1, -1
  savestate.save(anchor); savestate.load(anchor)
  local j = 0
  for k = 0, maxk - 1 do
    if k % 50 == 0 then
      if check_abort() then return false, "aborted" end
      local f = io.open(PROGRESS, 'w')
      if f then f:write(command_id .. ' ' .. k .. ' ' .. maxk); f:close() end
    end
    local t = u16(TM1)
    local need = (target - t) % 65536
    local wanted
    if target < 0 then
      wanted = true                                   -- target -1: any TID (tests)
    else
      wanted = in_window(need, lo, hi)
    end
    if wanted then
      tries = tries + 1
      local tid = press_test(anchor, j)
      last = tid
      if tid >= 0 then
        local d = (tid - t) % 65536
        if d < dmin then dmin = d end
        if d > dmax then dmax = d end
      end
      if target >= 0 and tid >= 0 and tid ~= target then
        local diff = (tid - target + 32768) % 65536 - 32768
        if diff >= -near and diff <= near then       -- close: press the same frame again
          for r = 1, retries do
            tries = tries + 1
            tid = press_test(anchor, j)
            if tid == target then break end
          end
        end
      end
      if tid == target or (target < 0 and tid >= 0) then
        last_seed = seed(); held = {}
        return true, "found=1\nk=" .. k .. "\nj=" .. j .. "\ntid=" .. tid .. "\ntries=" .. tries ..
                     "\ndmin=" .. dmin .. "\ndmax=" .. dmax
      end
      savestate.load(anchor)
      idle(j)
    end
    idle(1)
    j = j + 1
    if j == 16 then
      savestate.save(anchor); savestate.load(anchor)
      j = 0
    end
  end
  last_seed = seed(); held = {}
  return true, "found=0\nk=" .. maxk .. "\ntries=" .. tries .. "\ndmin=" .. dmin .. "\ndmax=" .. dmax ..
               "\nlast=" .. last
end

-- DELTAS n path: from the current naming state (cursor on OK), for k = 0..n-1
-- record d = TID - Timer1(at the press frame) as u16 little endian into path.
-- Same press/restore as TIDSCAN; leaves the state n idle frames later.
handlers.DELTAS = function(a)
  local n, path = tonumber(a[1]), a[2]
  local f = io.open(path, "wb")
  if not f then return false, "cannot open " .. tostring(path) end
  local roll = savestate.create()
  local t0 = os.clock()
  for k = 0, n - 1 do
    if k % 50 == 0 then
      if check_abort() then f:close(); return false, "aborted" end
      local pf = io.open(PROGRESS, 'w')
      if pf then pf:write(command_id .. ' ' .. k .. ' ' .. n); pf:close() end
    end
    local t = u16(TM1)
    savestate.save(roll)
    joypad.set(1, {A = true}); emu.frameadvance()
    local tid = -1
    for i = 1, 40 do
      joypad.set(1, {}); emu.frameadvance()
      local s = seed()
      if s and s < 65536 then tid = s; break end
    end
    savestate.load(roll)
    local d = tid >= 0 and (tid - t) % 65536 or 65535
    f:write(string.char(d % 256, math.floor(d / 256)))
    joypad.set(1, {}); emu.frameadvance()
  end
  f:close()
  last_seed = seed()
  return true, "secs=" .. string.format("%.1f", os.clock() - t0)
end

-- SPEEDMODE normal|nothrottle|turbo|maximum (VBA-RR emu.speedmode, if available)
handlers.SPEEDMODE = function(a)
  if emu.speedmode then emu.speedmode(a[1]); return true, "speed=" .. a[1] end
  return true, "speed=unsupported"
end

-- WAITVAL addr value max: advance frames until the u32 at addr equals value.
handlers.WAITVAL = function(a)
  local addr, val, maxf = tonumber(a[1], 16), tonumber(a[2], 16), tonumber(a[3])
  for i = 0, maxf do
    if u32(addr) == val then return true, "frames=" .. i end
    if check_abort() then return false, "aborted" end
    step()
  end
  return false, "timeout"
end

-- WAITCHANGE addr len max: advance frames until the bytes at addr differ from
-- their value at the start (or max frames). Returns frames waited and the
-- per-frame seed trace.
handlers.WAITCHANGE = function(a)
  local addr, len, maxf = tonumber(a[1], 16), tonumber(a[2]), tonumber(a[3])
  local init = read_hex(addr, len)
  local tr = {}
  for i = 1, maxf do
    if check_abort() then return false, "aborted" end
    step()
    tr[#tr + 1] = (last_seed and hex8(last_seed) or "-")
    if read_hex(addr, len) ~= init then
      return true, "frames=" .. i .. "\nvalue=" .. read_hex(addr, len) .. "\ntrace=" .. table.concat(tr, ",")
    end
  end
  return false, "timeout"
end

-- PRESSAT target key hold max: advance frames until the seed is `target`, then hold key for `hold` frames.
-- Optional: every prefix base -> every `every` frames keep a memory state
-- named prefix .. "_" .. (base + i) (auto-save during long waits; a retry
-- continues from the nearest one instead of the ready state). States of
-- other prefixes are dropped. `near`: one extra state at that frame (just
-- before the target, for retries at a measured offset).
handlers.PRESSAT = function(a)
  local target, key, hold, maxf = tonumber(a[1], 16), KEYS[a[2]], tonumber(a[3]), tonumber(a[4])
  local every, prefix, base, near = tonumber(a[5] or "0"), a[6], tonumber(a[7] or "0"), tonumber(a[8] or "-1")
  if prefix then
    for k, _ in pairs(mem_states) do
      if k:sub(1, 3) == "cp_" and k:sub(1, #prefix + 1) ~= prefix .. "_" then mem_states[k] = nil end
    end
  end
  local current = seed()
  for i = (flow and flow.start or 0), maxf do
    if flow and not flow_tick(i) then return false, "pause restore failed" end
    if i % 600 == 0 then
      local f = io.open(PROGRESS, 'w')
      if f then f:write(command_id .. ' ' .. (base + i) .. ' ' .. (base + maxf)); f:close() end
    end
    if prefix and i > 0 and ((every > 0 and (base + i) % every == 0) or base + i == near) then
      local s = savestate.create()
      savestate.save(s)
      mem_states[prefix .. "_" .. (base + i)] = s
    end
    if current == target then
      if check_abort() then return false, "aborted" end
      -- One pre-input point, replaced for the next ascending candidate.
      if probing_iv and prefix == "ivcursor" then
        handlers.MSAVE({"ivcursor"})
      end
      local f0 = emu.framecount()
      held = {[key] = true}
      for j = 1, hold do step() end
      held = {}; apply_input()
      return true, "waited=" .. i .. "\npress_frame=" .. f0 .. "\npress_seed=" .. hex8(target)
    end
    if cancelled(i, maxf) then return false, "aborted" end
    step()
    current = last_seed  -- step sampled this frame already
  end
  return false, "timeout seed=" .. hex8(seed())
end

-- WATCH addr len max [settle]: advance until the first 8 bytes at addr change
-- (PID/OTID written), then `settle` more frames so the struct is complete.
-- Returns the per-frame seed trace up to the change and the settled bytes.
handlers.WATCH = function(a)
  local addr, len, maxf = tonumber(a[1], 16), tonumber(a[2]), tonumber(a[3])
  local settle = tonumber(a[4] or "0")
  local init = read_hex(addr, 8)
  local tr = {}
  for i = 1, maxf do
    if check_abort() then return false, "aborted" end
    step()
    tr[#tr + 1] = (last_seed and hex8(last_seed) or "-")
    if read_hex(addr, 8) ~= init then
      local f_change = emu.framecount()
      for j = 1, settle do step() end
      return true, "frames=" .. i .. "\nframe=" .. f_change .. "\ndata=" .. read_hex(addr, len) ..
                   "\ntrace=" .. table.concat(tr, ",")
    end
  end
  return false, "timeout\ntrace=" .. table.concat(tr, ",")
end

-- REEL rod press maxf tasks: run a fishing attempt that has just been started
-- (rod used). Finds the game's fishing task in gTasks (hex address `tasks`;
-- priority 0xFF, data[15] = rod) and follows its state every frame until the
-- task ends. press=1 (Ruby / Sapphire / Emerald): press A 3 frames into each
-- "Oh! A bite!" wait (task step 7). The hook text gets HOOK_WAIT frames, then
-- A. Returns per frame "frame:seed:step:dotsRequired:rounds:lag" and how it
-- ended: hooked (task gone = encounter generated), fail (no bite / got away),
-- norod (no fishing task appeared: rod not registered or not facing water).
local HOOK_WAIT = 100      -- frames the hook text gets to print (rng/fishing_model.py)
local function find_fish_task(rod, base)
  -- gTasks: 16 tasks of 40 bytes (func, isActive, prev, next, priority, data[16])
  for k = 0, 15 do
    local a = base + 40 * k
    if u8(a + 4) == 1 and u8(a + 7) == 0xFF and u16(a + 38) == rod and u16(a + 8) < 16 then
      local fn = u32(a)
      if fn >= 0x08000000 and fn < 0x09000000 then return a end
    end
  end
  return nil
end

handlers.REEL = function(a)
  local rod, press, maxf, base = tonumber(a[1]), tonumber(a[2]), tonumber(a[3]), tonumber(a[4], 16)
  local task, seen, last_step, log_, a_frames = nil, false, -1, {}, 0
  for i = 1, maxf do
    if check_abort() then return false, "aborted" end
    local t = find_fish_task(rod, base)
    if t then
      task, seen = t, true
      local st = u16(t + 8)
      local lag = (emu.lagged and emu.lagged()) and 1 or 0
      log_[#log_ + 1] = i .. ":" .. hex8(seed()) .. ":" .. st .. ":" .. u16(t + 14) .. ":" .. u16(t + 32) .. ":" .. lag
      if st >= 11 and st <= 15 and last_step < 11 then
        return true, "result=fail\nstep=" .. st .. "\nframes=" .. i .. "\nlog=" .. table.concat(log_, ",")
      end
      if press == 1 and st == 7 then
        if last_step ~= 7 then a_frames = 0 end
        a_frames = a_frames + 1
        -- not on the first frame: the frame right after "Oh! A bite!" is
        -- sometimes a lag frame (no key read), which would make the press
        -- land one frame later depending on CPU timing
        held = (a_frames >= 3 and a_frames <= 8) and {A = true} or {}
      elseif st == 10 then
        -- "A Pokemon's on the hook!" waits for a button. Pressing during the
        -- printing would speed the text up by an amount that depends on frame
        -- parity, so let it print completely (slowest text speed: ~80
        -- frames), then press A once
        if last_step ~= 10 then a_frames = 0 end
        a_frames = a_frames + 1
        if a[5] == "WAIT119" and a_frames >= HOOK_WAIT then
          held = {}; apply_input()
          return true, "result=ready119\nframes=" .. i .. "\nlog=" .. table.concat(log_, ",")
        end
        held = (a_frames >= HOOK_WAIT and a_frames < HOOK_WAIT + 6) and {A = true} or {}
      else
        held = {}
      end
      last_step = st
    elseif not seen and i > 40 then
      held = {}; apply_input()
      return true, "result=norod\nframes=" .. i
    elseif seen then
      held = {}; apply_input()
      return true, "result=hooked\nframes=" .. i .. "\ntask=" .. hex8(task) .. "\nlog=" .. table.concat(log_, ",")
    end
    step()
  end
  held = {}; apply_input()
  return false, "timeout\nlog=" .. table.concat(log_, ",")
end

-- TRACEFILE n path: advance n frames, write the seed at the start of every
-- frame (n+1 values, little-endian u32) to a binary file.
handlers.TRACEFILE = function(a)
  local n, path = tonumber(a[1]), a[2]
  local f = io.open(path, "wb")
  if not f then return false, "cannot open " .. tostring(path) end
  local buf = {}
  local function put(s)
    buf[#buf + 1] = string.char(s % 256, math.floor(s / 256) % 256,
                                math.floor(s / 65536) % 256, math.floor(s / 16777216) % 256)
    if #buf >= 4096 then f:write(table.concat(buf)); buf = {} end
  end
  put(seed())
  for i = 1, n do
    if cancelled(i-1, n) then f:close(); return false, "aborted" end
    -- plain frame advance: the per-frame RNG bookkeeping of step() is not
    -- needed here and costs up to 400 LCG steps in Lua per frame
    apply_input(); emu.frameadvance()
    put(seed())
    if flow and not flow_tick(i) then f:close(); return false,"trace interrupted" end
    if i % 20000 == 0 and i < n then
      local p = io.open(PROGRESS, 'w')
      if p then p:write(command_id .. ' ' .. i .. ' ' .. n); p:close() end
    end
  end
  f:write(table.concat(buf)); f:close()
  last_seed = seed(); cur_index = nil
  return true, "frames=" .. n
end

handlers.SHOT = function(a)
  local ok, img = pcall(gui.gdscreenshot)
  if not ok or not img then return false, "gdscreenshot failed" end
  local f = io.open(a[1], "wb"); f:write(img); f:close()
  return true, ""
end

handlers.OVERLAY = function(a) overlay = table.concat(a, " "); return true, "" end

-- emu.pause() blocks immediately, so only set a flag here; poll() pauses
-- after the response has been written.
local pause_requested = false
handlers.PAUSE = function()
  held = {}; apply_input()
  pause_requested = true
  return true, "paused at frame " .. emu.framecount()
end

local running = true
handlers.PASS = function(a)
  passive = a[1] == "1"
  return true, ""
end
handlers.QUIT = function() running = false; return true, "bye" end

gui.register(function()
  local s = seed()
  local line = "RNG " .. (s and hex8(s) or "--------") ..
               "  +" .. tostring(frame_adv) .. "/f  idx " .. tostring(cur_index)
  gui.text(1, 1, line)
  gui.text(1, 150, overlay)
end)

local function poll()
  local f = io.open(CMD, "r")
  if not f then return end
  local line = f:read("*l") or ""
  f:close()
  os.remove(CMD)
  -- "<id> VERB a b ; VERB c ; ..." : several commands run back-to-back with no
  -- idle frames in between (needed for frame-exact sequences after LOAD).
  local id, rest = string.match(line, "^(%S+)%s+(.*)$")
  if not id then return end
  flow = nil
  command_id = id
  aborted = false
  log("cmd " .. line)
  local outs = {}
  for part in string.gmatch(rest, "[^;]+") do
    local words = {}
    for w in string.gmatch(part, "%S+") do words[#words + 1] = w end
    local verb = words[1]
    local args = {}
    for i = 2, #words do args[#args + 1] = words[i] end
    local h = handlers[verb or ""]
    if not h then write_resp(id, false, "unknown verb " .. tostring(verb)); return end
    -- No pcall: emu.frameadvance() yields, and Lua 5.1 cannot yield across
    -- pcall. A Lua error stops the bridge (Python then sees a timeout and the
    -- VBA-RR Lua console shows the error); handlers validate their inputs.
    local r1, r2 = h(args)
    if verb ~= "FLOW" then flow = nil end
    outs[#outs + 1] = (r2 or "")
    if not r1 then write_resp(id, false, table.concat(outs, "\n--\n")); return end
  end
  write_resp(id, true, table.concat(outs, "\n--\n"))
  if pause_requested then
    pause_requested = false
    log("pausing emulator")
    emu.pause()
  end
end

log("bridge started")
local n = 0
while running do
  poll()
  if not running then break end
  step()
  n = n + 1
  if n % 30 == 0 then
    local f = io.open(STATUS, "w")
    if f then
      f:write("frame=" .. emu.framecount() .. "\nseed=" .. (last_seed and hex8(last_seed) or "-") ..
              "\nadv=" .. frame_adv .. "\nindex=" .. tostring(cur_index) .. "\n")
      f:close()
    end
  end
end
held = {}; apply_input()
log("bridge stopped")
