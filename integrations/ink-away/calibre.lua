-- Calibre-Web NG provider for Ink Away. The reader signs in with the library's
-- own username and password and keeps only the device token the library hands
-- back, scoped to that one user.
local Common = require('ink/sync/providers/common')
local Errors = require('ink/sync/errors')
local Hash = require('ink/sync/hash')
local Http = require('ink/sync/http')
local Json = require('ink/sync/json')

local Calibre = { id = 'calibre', name = 'Calibre-Web NG' }
Calibre.__index = Calibre

function Calibre.validServer(server)
    if type(server) ~= 'string' or server:find('[%s?#@]') then return false end
    local authority = server:match('^https://([^/]+)')
    return authority and authority:match('^[%w%.%-]+:?%d*$') ~= nil
end

function Calibre.new(account)
    return setmetatable({ account = account, server = (account.server or ''):gsub('/+$', '') }, Calibre)
end

function Calibre:request(method, endpoint, path, revision, bodyfile, sinkfile, expected, after, generation)
    if not Calibre.validServer(self.server) then return nil, Errors.make('IA-S503', 'invalid HTTPS server') end
    local token = self.account.refresh_token
    if type(token) ~= 'string' or #token < 32 or #token > 256 or not token:match('^[%w_%-]+$') then
        return nil, Errors.make('IA-S201', 'invalid token')
    end
    local host = self.server:match('^https://([^/:]+)'):lower()
    local url = self.server .. '/api/ink-sync/v1/' .. endpoint
    local headers = { Authorization = 'Bearer ' .. token }
    if path then headers['X-Ink-Path'] = Common.urlencode(path) end
    if revision then headers['X-Ink-Revision'] = revision end
    if after then headers['X-Ink-After'] = Common.urlencode(after) end
    if generation then headers['X-Ink-Generation'] = generation end
    if expected then headers['X-Ink-Expected'] = expected end
    if bodyfile then headers['Content-Type'] = 'application/octet-stream'
    elseif method == 'POST' then headers['Content-Length'] = '0' end
    local reply, err = Http.request({ url = url, method = method, headers = headers,
        hosts = { host }, body_file = bodyfile, sink_file = sinkfile })
    if not reply then return nil, err end
    if reply.code < 200 or reply.code >= 300 then
        if sinkfile then os.remove(sinkfile) end
        local body = Json.decode(reply.body or '')
        local quota = type(body) == 'table' and body.error == 'quota_exceeded'
        local code = reply.code == 401 and 'IA-S201' or reply.code == 404 and 'IA-S307'
            or reply.code == 409 and 'IA-S305' or (reply.code == 413 and quota) and 'IA-S301'
            or reply.code == 413 and 'IA-S306' or 'IA-S303'
        return nil, Errors.make(code, 'HTTP ' .. tostring(reply.code))
    end
    return reply
end

-- Trade the library username and password for a device token. Returns the
-- token, or nil and an error; the password is not kept.
function Calibre.login(server, username, password, label)
    if not Calibre.validServer(server) then return nil, Errors.make('IA-S503', 'invalid HTTPS server') end
    server = server:gsub('/+$', '')
    local host = server:match('^https://([^/:]+)'):lower()
    local body = Json.encode({ username = username, password = password, label = label or 'reader' })
    local reply, err = Http.request({ url = server .. '/api/ink-sync/v1/login', method = 'POST',
        headers = { ['Content-Type'] = 'application/json' }, hosts = { host }, body = body })
    if not reply then return nil, err end
    if reply.code == 401 then return nil, Errors.make('IA-S201', 'wrong username or password') end
    if reply.code ~= 200 then return nil, Errors.make('IA-S303', 'HTTP ' .. tostring(reply.code)) end
    local data = Json.decode(reply.body or '')
    if type(data) ~= 'table' or type(data.token) ~= 'string' then return nil, Errors.make('IA-S304') end
    return data.token
end

function Calibre:accountInfo()
    local r, e = self:request('GET', 'account')
    if not r then return nil, e end
    local data = Json.decode(r.body)
    if type(data) ~= 'table' or type(data.id) ~= 'string' then return nil, Errors.make('IA-S304') end
    data.id = self.server .. ':' .. data.id
    return data
end

function Calibre:list(_cursor)
    local entries, after, generation = {}, nil, nil
    for _page = 1, 1000 do
        local r, e = self:request('GET', 'files', nil, nil, nil, nil, nil, after, generation)
        if not r then return nil, e end
        local data = Json.decode(r.body)
        if type(data) ~= 'table' or type(data.entries) ~= 'table' then return nil, Errors.make('IA-S304') end
        if type(data.generation) ~= 'string' or (generation and generation ~= data.generation) then
            return nil, Errors.make('IA-S305', 'listing changed')
        end
        generation = data.generation
        for _, entry in ipairs(data.entries) do entries[#entries + 1] = entry end
        if not data.next or data.next == Json.null then return { entries = entries, cursor = 'full', reset = true } end
        if type(data.next) ~= 'string' or data.next == after then return nil, Errors.make('IA-S304') end
        after = data.next
    end
    return nil, Errors.make('IA-S304', 'too many pages')
end

function Calibre:download(rel, rev, dest)
    local r, e = self:request('GET', 'file', rel, rev, nil, dest)
    if not r then return nil, e end
    local digest, size = Hash.file(dest)
    if not digest or digest ~= r.headers['x-ink-hash'] or not r.headers['x-ink-revision'] then
        os.remove(dest); return nil, Errors.make('IA-S304', 'file integrity mismatch')
    end
    return { rel = rel, rev = r.headers['x-ink-revision'], size = size, hash = digest }
end

function Calibre:upload(src, rel, expect)
    local r, e = self:request('PUT', 'file', rel, nil, src, nil, expect)
    if not r then return nil, e end
    local meta = Json.decode(r.body)
    local digest, size = Hash.file(src)
    if type(meta) ~= 'table' or not digest or meta.hash ~= digest or meta.size ~= size or not meta.rev then
        return nil, Errors.make('IA-S304', 'upload integrity mismatch')
    end
    return meta
end

function Calibre:delete(rel, rev)
    if not rev then return nil, Errors.make('IA-S305', 'missing revision') end
    local r, e = self:request('DELETE', 'file', rel, nil, nil, nil, rev)
    if not r then return nil, e end
    return true
end

function Calibre:revisions(rel)
    local r, e = self:request('GET', 'history', rel)
    if not r then return nil, e end
    local data = Json.decode(r.body)
    if type(data) ~= 'table' or type(data.revisions) ~= 'table' then return nil, Errors.make('IA-S304') end
    return data.revisions
end

function Calibre:restore(rel, rev)
    local r, e = self:request('POST', 'restore', rel, rev, nil)
    if not r then return nil, e end
    local meta = Json.decode(r.body)
    if type(meta) ~= 'table' or not meta.rev then return nil, Errors.make('IA-S304') end
    return meta
end

function Calibre:hashFile(path) return Hash.file(path) end

return Calibre
