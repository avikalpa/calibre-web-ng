-- A local-only integration test. The transport redirects the test host to an
-- isolated HTTP server; production always uses Ink Away's verified HTTPS.
local root, provider = assert(arg[1]), assert(arg[2])
package.path = root .. '/?.lua;' .. root .. '/?/init.lua;./common/?.lua;./frontend/?.lua;./?.lua;' .. package.path
package.cpath = './common/?.so;' .. package.cpath
package.preload['ink/l10n'] = function() return function(s) return s end end
local Http = require('ink/sync/http')
local http = require('socket.http')
local ltn12 = require('ltn12')
local base = assert(os.getenv('INK_TEST_BASE'))
Http.transport = function(spec)
    local sink, parts, source, f = nil, {}, nil, nil
    if spec.sink_file then
        f = assert(io.open(spec.sink_file, 'wb')); sink = ltn12.sink.file(f)
    else sink = ltn12.sink.table(parts) end
    local headers = spec.headers or {}
    if spec.body_file then
        local body = assert(io.open(spec.body_file, 'rb'))
        local len = body:seek('end'); body:seek('set', 0)
        headers['Content-Length'] = tostring(len); source = ltn12.source.file(body)
    end
    local url = spec.url:gsub('^https://example%.test', base)
    local ok, status, h = http.request({ url=url, method=spec.method, headers=headers, source=source, sink=sink, redirect=false })
    if f then pcall(f.close, f) end
    assert(ok == 1, tostring(status))
    local lower = {}; for k,v in pairs(h or {}) do lower[k:lower()] = v end
    return { code=tonumber(status), headers=lower, body=table.concat(parts) }
end
local Calibre = assert(loadfile(provider))()
local a = Calibre.new({ server='https://example.test', refresh_token=assert(os.getenv('INK_TEST_TOKEN')) })
local b = Calibre.new({ server='https://example.test', refresh_token=assert(os.getenv('INK_TEST_TOKEN_2')) })
local other = Calibre.new({ server='https://example.test', refresh_token=assert(os.getenv('INK_TEST_OTHER')) })
assert(a:accountInfo().id == b:accountInfo().id)
local one, two = os.tmpname(), os.tmpname()
local f = assert(io.open(one,'wb')); f:write('first ink'); f:close()
local original = assert(a:upload(one, '.areas/books/test/inkaway.lua', nil))
assert(#assert(b:list(nil)).entries == 1)
local received = assert(b:download('.areas/books/test/inkaway.lua', nil, two))
assert(received.hash == original.hash)
local read = assert(io.open(two, 'rb')); assert(read:read('*a') == 'first ink'); read:close()
local changed = assert(io.open(one, 'wb')); changed:write('second ink'); changed:close()
local updated = assert(a:upload(one, '.areas/books/test/inkaway.lua', original.rev))
local stale, err = b:upload(two, '.areas/books/test/inkaway.lua', original.rev)
assert(not stale and err.code == 'IA-S305')
assert(#assert(a:revisions('.areas/books/test/inkaway.lua')) == 2)
assert(a:delete('.areas/books/test/inkaway.lua', updated.rev))
assert(#assert(a:list(nil)).entries == 0)
assert(a:restore('.areas/books/test/inkaway.lua', original.rev))
assert(#assert(other:list(nil)).entries == 0)
os.remove(one); os.remove(two)
print('Two-reader HTTP round trip, stale-write protection, history and isolation passed')

-- Exercise Ink Away's real merge engine with two independent scratch readers.
local upstream = assert(os.getenv('INK_TEST_UPSTREAM'))
local work = assert(os.getenv('INK_TEST_WORK'))
package.path = upstream .. '/tests/?.lua;' .. upstream .. '/tests/mock/?.lua;' .. package.path
require('testenv')
local Areas = require('ink/sync/areas')
local BookIndex = require('ink/sync/bookindex')
local BookInk = require('ink/reader/bookink')
local Engine = require('ink/sync/engine')
local Prefs = require('ink/sync/prefs')
local Project = require('ink/project')
local State = require('ink/sync/state')
local function reader(name, client)
    local dir = work .. '/' .. name
    assert(os.execute("mkdir -p '" .. dir .. "/lib' '" .. dir .. "/sync' '" .. dir .. "/app' '" .. dir .. "/book.sdr'") == 0)
    local settings = {}; settings[Areas.SETTING .. 'bookink'] = true
    return { name=name, dir=dir, root=dir..'/lib', sync=dir..'/sync', app=dir..'/app',
        backup=dir..'/backup', provider=client, settings=settings, state=State.load(dir..'/sync') }
end
local clock = 2000000
local function run(r)
    clock = clock + 100
    local areas = Areas.build({ get=function(k) return r.settings[k] end, root=r.root,
        appPath=function(name) return r.app..'/'..name end,
        books=function() return BookIndex.list(r.sync) end, merge=BookInk.merge,
        prefsPath=r.sync..'/preferences.json', mergePrefs=Prefs.merge })
    local result = Engine.run({ root=r.root, provider=r.provider, state=r.state, backup_dir=r.backup,
        device=r.name, areas=areas, now=function() return clock end, sleep=function() end,
        stop=function() return false end, validate=function(rel, path)
            if rel == Prefs.REL then return Prefs.valid(path) end
            if rel:match('/inkaway%.lua$') then return BookInk.valid(path) end
            if not rel:match('%.inkaway$') then return true end
            return Project.load(path) and true or false
        end })
    assert(not result.fatal, result.fatal and result.fatal.code or '')
    assert(#result.errors == 0, result.errors[1] and result.errors[1].err.code or '')
    return result
end
local A, B = reader('reader-a', a), reader('reader-b', b)
local md5 = '0123456789abcdef0123456789abcdef'
local function stroke(n) return { op={kind='stroke',n=n}, a={page=1,x=n,y=n} } end
local function save(r, items) assert(BookInk.save(r.dir..'/book.sdr', {version=1,items=items})) end
local function count(r) return #BookInk.load(r.dir..'/book.sdr').items end
BookIndex.note(A.sync, md5, A.dir..'/book.sdr', A.dir..'/Book.epub')
BookIndex.note(B.sync, md5, B.dir..'/book.sdr', B.dir..'/Book.epub')
save(A, {stroke(1), stroke(2)})
assert(run(A).uploaded >= 1)
run(B); assert(count(B) == 2)
save(A, {stroke(1), stroke(2), stroke(3)})
save(B, {stroke(1), stroke(2), stroke(4)})
run(A); local merged = run(B); assert(merged.merged == 1 and count(B) == 4)
run(A); assert(count(A) == 4)
print('Real Ink Away engine synchronized and merged book ink between two scratch readers')
-- A second document exercises the same path for a PDF with a distinct identity.
local pdfmd5 = 'fedcba9876543210fedcba9876543210'
for _, r in ipairs({ A, B }) do
    assert(os.execute("mkdir -p '" .. r.dir .. "/paper.sdr'") == 0)
    BookIndex.note(r.sync, pdfmd5, r.dir..'/paper.sdr', r.dir..'/Paper.pdf')
end
assert(BookInk.save(B.dir..'/paper.sdr', {version=1,items={stroke(10)}}))
run(B); run(A)
assert(#BookInk.load(A.dir..'/paper.sdr').items == 1)
print('Synthetic PDF ink synchronized in the opposite direction')
